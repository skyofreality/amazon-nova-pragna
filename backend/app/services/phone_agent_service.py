"""
Phone Agent Service
Handles automated phone calls to restaurants using Twilio + Nova Sonic
Sonic-first version: no rule-based fast path, no thinking filler
"""

import os
import random
import re
from datetime import datetime
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather

from app.services.aws_service import (
    call_nova_sonic_conversation,
    get_last_nova_sonic_error_code,
)


# Active call sessions (in-memory for MVP)
active_calls = {}


def get_twilio_client():
    """Initialize Twilio client with credentials."""
    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")

    if not account_sid or not auth_token:
        raise ValueError("Twilio credentials not configured")

    return Client(account_sid, auth_token)


def format_spoken_date(date_str: str) -> str:
    """Convert 2026-03-30 -> March 30th"""
    if not date_str:
        return ""

    raw = str(date_str).strip()

    conversational = re.sub(r",?\s+20\d{2}\b", "", raw).strip()
    if conversational != raw and any(
        month in conversational.lower()
        for month in [
            "january", "february", "march", "april", "may", "june",
            "july", "august", "september", "october", "november", "december"
        ]
    ):
        return conversational

    try:
        dt = datetime.strptime(raw, "%Y-%m-%d")
        day = dt.day
        if 10 <= day % 100 <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
        return dt.strftime("%B ") + f"{day}{suffix}"
    except Exception:
        return raw


def format_spoken_time(time_str: str) -> str:
    """Convert 20:00 -> 8 PM"""
    if not time_str:
        return ""

    try:
        dt = datetime.strptime(time_str, "%H:%M")
        spoken = dt.strftime("%I:%M %p").lstrip("0")
        spoken = spoken.replace(":00 ", " ")
        return spoken
    except Exception:
        return time_str


def _first_sentence(text: str) -> str:
    """Keep only the first sentence to avoid long robotic replies."""
    if not text:
        return ""

    for sep in [". ", "? ", "! ", "\n"]:
        if sep in text:
            return text.split(sep, 1)[0].strip(" .!?\n\t")

    return text.strip()


def humanize_agent_response(text: str) -> str:
    """Light post-processing to keep responses short and phone-natural."""
    if not text:
        return ""

    response = text.strip().strip("\"'")

    banned_starts = [
        "how can i help",
        "how may i help",
        "how may i assist",
        "how can i assist",
        "i can help you",
        "as an ai",
        "i'm an ai",
        "i am an ai",
    ]
    lower = response.lower()

    if any(lower.startswith(x) for x in banned_starts):
        return "Hi, I'd like to make a reservation."

    replacements = {
        "I would like to": "I'd like to",
        "do not": "don't",
        "cannot": "can't",
        "The reservation is for": "It's for",
        "The time is": "It's",
        "The date is": "It's",
        "Thank you very much": "Thanks so much",
    }

    for src, dst in replacements.items():
        response = response.replace(src, dst)

    response = _first_sentence(response)

    # Trim overly long responses for phone flow
    words = response.split()
    if len(words) > 16:
        response = " ".join(words[:16]).rstrip(",;:")

    # Remove accidental multi-sentence style even after trimming
    response = response.replace("\n", " ").strip()

    return response


def build_human_opening() -> str:
    """Generate a natural-sounding first line for the call."""
    templates = [
        "Hi, I'd like to make a reservation.",
        "Hello, I'd like to book a table.",
        "Hi, can I make a reservation?",
    ]
    return random.choice(templates)


class PhoneAgentSession:
    """Manages state for a single phone call."""

    def __init__(self, call_sid: str, booking_details: dict):
        self.call_sid = call_sid
        self.booking_details = booking_details
        self.conversation_history = []
        self.state = "OPENING"  # OPENING -> BOOKING_IN_PROGRESS -> WRAPPING_UP -> COMPLETE / FAILED
        self.confirmation_number = None
        self.attempts = 0
        self.max_attempts = 3
        self.start_time = datetime.now()
        self.nova_enabled = True
        self.session_id = None

    def add_exchange(self, role: str, message: str):
        """Add conversation exchange to history."""
        if not message:
            return

        self.conversation_history.append({
            "role": role,
            "message": message,
            "timestamp": datetime.now().isoformat()
        })

    def get_context(self) -> dict:
        """Get structured booking context for Nova."""
        raw_date = self.booking_details.get("date")
        raw_time = self.booking_details.get("time")

        return {
            "restaurant": self.booking_details.get("restaurant_name", ""),
            "date": raw_date,
            "time": raw_time,
            "spoken_date": format_spoken_date(raw_date),
            "spoken_time": format_spoken_time(raw_time),
            "party_size": self.booking_details.get("party_size", ""),
            "customer_name": self.booking_details.get("customer_name") or os.getenv("USER_NAME", "Avin Arham"),
            "customer_phone": self.booking_details.get("customer_phone") or os.getenv("USER_PHONE", "+60-108284521"),
            "customer_email": self.booking_details.get("customer_email") or os.getenv("USER_EMAIL", "mahajanavin17@gmail.com"),
            "state": self.state,
            "history": self.conversation_history[-4:],
        }


def build_sonic_system_prompt(context: dict, latest_restaurant_utterance: str) -> str:
    """Build a tighter, turn-focused system prompt for Nova Sonic."""
    return f"""
You are a CUSTOMER calling a restaurant to make a reservation.

The other speaker is restaurant staff.
You must stay in the role of the CUSTOMER at all times.

Restaurant name:
{context["restaurant"]}

Known booking details:
- Date: {context.get("spoken_date") or context["date"]}
- Time: {context.get("spoken_time") or context["time"]}
- Party size: {context["party_size"]}
- Reservation name: {context["customer_name"]}
- Phone: {context["customer_phone"]}
- Email: {context["customer_email"]}

Current call phase:
{context["state"]}

Restaurant's MOST RECENT utterance:
"{latest_restaurant_utterance}"

Rules:
- Reply to the MOST RECENT restaurant utterance directly.
- Output exactly one short spoken sentence.
- Answer only what they just asked.
- Do not jump ahead to another detail unless asked.
- If they are confirming details, confirm them.
- If they ask for the reservation name, provide the name only.
- If they ask for the date, time, party size, phone, or email, answer only that detail.
- If they are unclear, politely ask them to repeat.
- Do not add filler like "Hmm, let me think" or "Let me check."
- Do not sound like an assistant, receptionist, chatbot, or AI.
- Do not explain your reasoning.
- Do not include labels, quotation marks, or extra commentary.
- Keep it natural, polite, and concise for a live phone call.

Examples:
Restaurant: What date would you like?
You: April 1st.

Restaurant: What time?
You: 7 PM.

Restaurant: For how many people?
You: 4 people.

Restaurant: Name for the booking?
You: It's under {context["customer_name"]}.

Restaurant: April 1st at 7 PM for 4 people, is that correct?
You: Yes, that's correct.

Restaurant: Sorry, can you repeat that?
You: Sure, April 1st.

Return only the exact sentence to say next.
""".strip()


def update_conversation_state(session: PhoneAgentSession, restaurant_speech: str | None, agent_response: str | None):
    """Keep state lightweight so it doesn't overpower turn-level reasoning."""
    if session.state == "OPENING":
        session.state = "BOOKING_IN_PROGRESS"

    if not restaurant_speech:
        return

    lower_speech = restaurant_speech.lower()

    # Signals that the reservation is being wrapped up or completed
    completion_phrases = [
        "reservation confirmed",
        "booking confirmed",
        "you're confirmed",
        "you are confirmed",
        "you're booked",
        "you are booked",
        "we have you booked",
        "reservation is done",
        "booking is done",
        "your reservation is done",
        "reserved for",
        "confirmed for",
        "all set",
        "you're all set",
        "you are all set",
    ]

    wrapping_phrases = [
        "name for the booking",
        "under what name",
        "phone number",
        "contact number",
        "email address",
        "can i get your name",
    ]

    if any(p in lower_speech for p in wrapping_phrases):
        session.state = "WRAPPING_UP"

    if any(p in lower_speech for p in completion_phrases):
        session.state = "COMPLETE"

    # Try to extract confirmation/reference code if present.
    # Keep patterns strict to avoid false positives (e.g., matching "id" in "afraid").
    conf_patterns = [
        r"\b(?:confirmation|reference)\s*(?:number|code|id)?\s*[:#-]?\s*"
        r"((?=[A-Z0-9-]*\d)[A-Z0-9-]{4,20})\b",
        r"\bbooking\s*id\s*[:#-]?\s*((?=[A-Z0-9-]*\d)[A-Z0-9-]{4,20})\b",
    ]
    for pattern in conf_patterns:
        match = re.search(pattern, restaurant_speech, re.IGNORECASE)
        if match:
            session.confirmation_number = match.group(1)
            session.state = "COMPLETE"
            break


def generate_fallback_response(session: PhoneAgentSession, restaurant_speech: str | None = None) -> str:
    """Fallback only when Nova Sonic is unavailable or errors."""
    context = session.get_context()
    speech = (restaurant_speech or "").lower()

    if session.state == "OPENING":
        return build_human_opening()

    if any(x in speech for x in ["what date", "which date", "what day"]):
        return f"{context['spoken_date']}."

    if any(x in speech for x in ["what time", "which time"]):
        return f"{context['spoken_time']}."

    if any(x in speech for x in ["how many", "party size", "for how many", "how many people"]):
        return f"{context['party_size']} people."

    if any(x in speech for x in ["what name", "under what name", "name for the booking", "name please"]):
        return f"It's under {context['customer_name']}."

    if "phone" in speech or "contact number" in speech:
        return f"My number is {context['customer_phone']}."

    if "email" in speech:
        return f"My email is {context['customer_email']}."

    if any(x in speech for x in ["is that correct", "is that right", "correct?", "right?"]):
        return "Yes, that's correct."

    if session.state == "WRAPPING_UP":
        return f"It's under {context['customer_name']}."

    if session.state == "COMPLETE":
        return "Perfect, thank you."

    return "Sorry, could you repeat that?"


def initiate_restaurant_call(restaurant_phone, booking_details, session_id, webhook_base_url=None):
    """
    Initiate phone call to restaurant.

    Args:
        restaurant_phone: Restaurant's phone number (E.164 format)
        booking_details: Dict with restaurant_name, date, time, party_size
        session_id: Booking session ID
        webhook_base_url: Optional public callback base URL from current request host

    Returns:
        Dict with call_sid and status
    """
    try:
        client = get_twilio_client()

        from_number = os.getenv("TWILIO_PHONE_NUMBER")
        backend_url = (webhook_base_url or os.getenv("BACKEND_URL") or "").rstrip("/")

        if not from_number:
            raise ValueError("TWILIO_PHONE_NUMBER not configured")

        if not backend_url:
            raise ValueError("BACKEND_URL not configured; set it to your public tunnel URL")

        if "localhost" in backend_url or "127.0.0.1" in backend_url:
            raise ValueError("BACKEND_URL must be a public URL reachable by Twilio (not localhost)")

        callback_url = f"{backend_url}/api/call/handle"
        status_callback_url = f"{backend_url}/api/call/status"

        print(f"[PHONE AGENT] Initiating call to {restaurant_phone}")
        print(
            f"[PHONE AGENT] Booking: {booking_details.get('restaurant_name')} "
            f"on {booking_details.get('date')} at {booking_details.get('time')}"
        )

        call = client.calls.create(
            to=restaurant_phone,
            from_=from_number,
            url=callback_url,
            status_callback=status_callback_url,
            status_callback_event=["completed", "failed"],
            record=True,
            timeout=60,
            machine_detection="DetectMessageEnd",
        )

        session = PhoneAgentSession(call.sid, booking_details)
        session.session_id = session_id
        active_calls[call.sid] = session

        print(f"[PHONE AGENT] Call initiated: {call.sid}")

        return {
            "success": True,
            "call_sid": call.sid,
            "status": "initiated",
            "restaurant_phone": restaurant_phone,
        }

    except Exception as e:
        print(f"[PHONE AGENT] Error initiating call: {e}")
        return {
            "success": False,
            "error": str(e),
        }


def generate_agent_response(session: PhoneAgentSession, restaurant_speech: str | None = None) -> str:
    """
    Generate what the agent should say next using Nova Sonic.

    Args:
        session: PhoneAgentSession instance
        restaurant_speech: What the restaurant staff just said (or None for first message)

    Returns:
        String response for agent to say
    """
    context = session.get_context()

    print("\n[PHONE AGENT] === Generating Response ===", flush=True)
    print(f"[PHONE AGENT] State: {session.state}", flush=True)
    print(f"[PHONE AGENT] Restaurant said: '{restaurant_speech}'", flush=True)
    print(f"[PHONE AGENT] Conversation history length: {len(session.conversation_history)}", flush=True)

    # First turn: deterministic opening to avoid role inversion on call start
    if not session.conversation_history:
        opening_message = build_human_opening()
        session.add_exchange("agent", opening_message)
        session.state = "BOOKING_IN_PROGRESS"
        print(f"[PHONE AGENT] Deterministic opening: '{opening_message}'", flush=True)
        return opening_message

    # Add latest restaurant speech once
    if restaurant_speech:
        last_exchange = session.conversation_history[-1] if session.conversation_history else None
        if not last_exchange or last_exchange["role"] != "restaurant" or last_exchange["message"] != restaurant_speech:
            session.add_exchange("restaurant", restaurant_speech)

    # If Nova disabled for session, use fallback immediately
    if not session.nova_enabled:
        fallback = humanize_agent_response(generate_fallback_response(session, restaurant_speech))
        session.add_exchange("agent", fallback)
        update_conversation_state(session, restaurant_speech, fallback)
        print("[PHONE AGENT] Nova disabled for session; using fallback", flush=True)
        print(f"[PHONE AGENT] Fallback response: '{fallback}'", flush=True)
        return fallback

    latest_restaurant_utterance = restaurant_speech or ""
    system_prompt = build_sonic_system_prompt(context, latest_restaurant_utterance)

    print("[PHONE AGENT] Conversation history:", flush=True)
    for i, exchange in enumerate(session.conversation_history[-4:]):
        print(f"  {i + 1}. {exchange['role']}: {exchange['message'][:120]}", flush=True)

    try:
        print("[PHONE AGENT] Calling Nova Sonic...", flush=True)

        response = call_nova_sonic_conversation(
            conversation_history=session.conversation_history[-4:],
            system_prompt=system_prompt,
        )

        if response:
            response = response.strip().strip("\"'")

            role_inversion_phrases = [
                "how can i help",
                "how may i help",
                "how may i assist",
                "how can i assist",
                "what can i help",
                "welcome to",
                "thank you for calling",
            ]
            lower_response = response.lower()

            if any(phrase in lower_response for phrase in role_inversion_phrases):
                print("[PHONE AGENT] Role inversion detected; using fallback", flush=True)
                response = generate_fallback_response(session, restaurant_speech)

            response = humanize_agent_response(response)

            if not response:
                response = humanize_agent_response(generate_fallback_response(session, restaurant_speech))

            session.add_exchange("agent", response)
            update_conversation_state(session, restaurant_speech, response)

            print(f"[PHONE AGENT] Nova Sonic response: '{response}'", flush=True)
            print(f"[PHONE AGENT] Updated state to: {session.state}", flush=True)

            return response

        print("[PHONE AGENT] Nova Sonic returned None, using fallback", flush=True)
        error_code = get_last_nova_sonic_error_code()
        if error_code == "ExpiredTokenException":
            session.nova_enabled = False
            print("[PHONE AGENT] Disabling Nova for this call: AWS token expired", flush=True)

        fallback = humanize_agent_response(generate_fallback_response(session, restaurant_speech))
        session.add_exchange("agent", fallback)
        update_conversation_state(session, restaurant_speech, fallback)
        return fallback

    except Exception as e:
        print(f"[PHONE AGENT] Error generating response: {e}", flush=True)
        import traceback
        traceback.print_exc()

        error_code = get_last_nova_sonic_error_code()
        if error_code == "ExpiredTokenException":
            session.nova_enabled = False
            print("[PHONE AGENT] Disabling Nova for this call after exception: AWS token expired", flush=True)

        fallback = humanize_agent_response(generate_fallback_response(session, restaurant_speech))
        session.add_exchange("agent", fallback)
        update_conversation_state(session, restaurant_speech, fallback)
        return fallback


def generate_twiml_response(call_sid: str, agent_message: str, base_url: str) -> str:
    """
    Generate TwiML XML for Twilio to execute.
    base_url should be like: https://fresh-chart-drew-alpine.trycloudflare.com
    """
    response = VoiceResponse()
    base_url = (base_url or "").rstrip("/")

    session = active_calls.get(call_sid)

    if session and session.state in ["COMPLETE", "FAILED"]:
        response.say(agent_message, voice="Polly.Joanna")
        response.hangup()
        return str(response)

    process_url = f"{base_url}/api/call/process?call_sid={call_sid}"

    gather = Gather(
        input="speech",
        action=process_url,
        method="POST",
        speech_timeout="auto",
        language="en-US",
        hints="reservation, booking, confirm, date, time, party, people, name, phone, email",
    )

    gather.say(agent_message, voice="Polly.Joanna")
    response.append(gather)

    # If no input is detected after Gather, redirect back to process handler.
    # Your route should increment attempts and decide whether to retry or fail.
    response.redirect(process_url, method="POST")

    return str(response)


def parse_confirmation_from_conversation(session: PhoneAgentSession):
    """
    Extract booking confirmation from conversation history.

    Returns:
        Dict with confirmation details or None
    """
    if session.confirmation_number:
        return {
            "confirmation_number": session.confirmation_number,
            "method": "phone",
            "call_sid": session.call_sid,
            "duration": (datetime.now() - session.start_time).seconds,
            "conversation": session.conversation_history,
        }

    for exchange in reversed(session.conversation_history):
        if exchange["role"] != "restaurant":
            continue

        message = exchange["message"]
        lower_message = message.lower()

        if any(word in lower_message for word in ["confirm", "booked", "reservation", "reference"]):
            match = re.search(r"\b([A-Z0-9\-]{4,12})\b", message, re.IGNORECASE)
            if match:
                return {
                    "confirmation_number": match.group(1),
                    "method": "phone",
                    "call_sid": session.call_sid,
                    "duration": (datetime.now() - session.start_time).seconds,
                    "conversation": session.conversation_history,
                }

    return None


def get_call_status(call_sid: str):
    """Get current status of a call."""
    session = active_calls.get(call_sid)
    if not session:
        return {"error": "Call not found", "status": "unknown"}

    return {
        "call_sid": call_sid,
        "status": session.state,
        "confirmation": session.confirmation_number,
        "duration": (datetime.now() - session.start_time).seconds,
        "exchanges": len(session.conversation_history),
    }


def cleanup_completed_call(call_sid: str):
    """Remove call from active sessions after completion."""
    if call_sid in active_calls:
        session = active_calls[call_sid]
        print(f"[PHONE AGENT] Call {call_sid} completed in {session.state} state")
        return active_calls.pop(call_sid)
    return None
