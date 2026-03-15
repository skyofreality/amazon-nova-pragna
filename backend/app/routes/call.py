"""
Call Routes
Handles Twilio phone call webhooks and conversation flow
"""
import os
from flask import Blueprint, request, Response
from app.services.email_service import send_booking_confirmation_email
from app.services.phone_agent_service import (
    initiate_restaurant_call,
    generate_agent_response,
    generate_twiml_response,
    get_call_status,
    cleanup_completed_call,
    active_calls
)

call_bp = Blueprint('call', __name__)


def _resolve_webhook_base_url(req):
    """Resolve the public base URL for Twilio callbacks.

    Prefer the current request host because it reflects the live tunnel URL.
    Fall back to BACKEND_URL only if needed.
    """
    request_base = (req.host_url or '').rstrip('/')
    env_base = (os.getenv('BACKEND_URL') or '').rstrip('/')

    if request_base and 'localhost' not in request_base and '127.0.0.1' not in request_base:
        return request_base

    if env_base:
        return env_base

    return request_base or 'http://localhost:5000'


@call_bp.route('/call/initiate', methods=['POST'])
def initiate_call():
    """
    Initiate a phone call to restaurant
    
    Request:
    {
        "restaurant_phone": "+1-555-123-4567",
        "booking_details": {
            "restaurant_name": "W Wet Deck",
            "date": "February 24th",
            "time": "6:00 PM",
            "party_size": 2,
            "customer_name": "Avin Arham",
            "customer_phone": "+60-108284521"
        },
        "session_id": "uuid"
    }
    
    Response:
    {
        "success": true,
        "call_sid": "CA...",
        "status": "initiated"
    }
    """
    try:
        data = request.json
        
        restaurant_phone = data.get('restaurant_phone')
        booking_details = data.get('booking_details', {})
        booking_details['customer_name'] = booking_details.get('customer_name') or os.getenv('USER_NAME', 'Guest')
        booking_details['customer_email'] = booking_details.get('customer_email') or os.getenv('USER_EMAIL')
        booking_details['customer_phone'] = booking_details.get('customer_phone') or os.getenv('USER_PHONE')
        session_id = data.get('session_id')
        
        if not restaurant_phone:
            return {'error': 'restaurant_phone required'}, 400
        
        if not booking_details.get('restaurant_name'):
            return {'error': 'booking_details.restaurant_name required'}, 400
        
        # Initiate call
        result = initiate_restaurant_call(
            restaurant_phone,
            booking_details,
            session_id,
            webhook_base_url=_resolve_webhook_base_url(request)
        )
        
        if result.get('success'):
            return result, 200
        else:
            return result, 500
    
    except Exception as e:
        print(f"[CALL] Error in initiate_call: {e}")
        return {'error': str(e)}, 500


@call_bp.route('/call/handle', methods=['POST'])
def handle_call():
    """
    Twilio webhook - Called when call connects
    This is the FIRST interaction with restaurant
    """
    try:
        call_sid = request.form.get('CallSid')
        call_status = request.form.get('CallStatus')
        
        print(f"\n[CALL] ======================================", flush=True)
        print(f"[CALL] Call connected: {call_sid}", flush=True)
        print(f"[CALL] Status: {call_status}", flush=True)
        print(f"[CALL] ======================================\n", flush=True)
        
        # Get session
        session = active_calls.get(call_sid)
        if not session:
            print(f"[CALL] WARNING: Session not found for {call_sid}", flush=True)
            # Create minimal response
            response = Response()
            response.data = '<Response><Say voice="Polly.Joanna">Sorry, there was an error. Goodbye.</Say><Hangup/></Response>'
            response.headers['Content-Type'] = 'text/xml'
            return response
        
        # Check if answered by machine/voicemail
        answered_by = request.form.get('AnsweredBy')
        if answered_by in ['machine_start', 'fax']:
            print(f"[CALL] Voicemail detected, hanging up", flush=True)
            session.state = 'FAILED'
            response = Response()
            response.data = '<Response><Hangup/></Response>'
            response.headers['Content-Type'] = 'text/xml'
            return response
        
        # Generate first message (greeting)
        print(f"[CALL] Generating initial greeting...", flush=True)
        agent_message = generate_agent_response(session, restaurant_speech=None)
        print(f"[CALL] >>> Agent greets: '{agent_message}'", flush=True)
        
        # Generate TwiML
        base_url = _resolve_webhook_base_url(request)
        twiml = generate_twiml_response(call_sid, agent_message, base_url)
        
        # Return TwiML
        response = Response()
        response.data = twiml
        response.headers['Content-Type'] = 'text/xml'
        return response
    
    except Exception as e:
        print(f"[CALL] Error in handle_call: {e}", flush=True)
        import traceback
        traceback.print_exc()
        response = Response()
        response.data = '<Response><Say voice="Polly.Joanna">Sorry, there was an error.</Say><Hangup/></Response>'
        response.headers['Content-Type'] = 'text/xml'
        return response


@call_bp.route('/call/process', methods=['POST'])
def process_call():
    """
    Twilio webhook - Called after restaurant speaks
    Process their response and generate next agent message
    """
    try:
        call_sid = request.args.get('call_sid') or request.form.get('CallSid')
        restaurant_speech = request.form.get('SpeechResult', '')
        
        print(f"\n[CALL] ========================================", flush=True)
        print(f"[CALL] Processing speech for call: {call_sid}", flush=True)
        print(f"[CALL] Restaurant said: '{restaurant_speech}'", flush=True)
        print(f"[CALL] ========================================\n", flush=True)
        
        # Get session
        session = active_calls.get(call_sid)
        if not session:
            print(f"[CALL] ERROR: Session not found for {call_sid}", flush=True)
            response = Response()
            response.data = '<Response><Say voice="Polly.Joanna">Sorry, there was an error. Goodbye.</Say><Hangup/></Response>'
            response.headers['Content-Type'] = 'text/xml'
            return response
        
        # Increment attempts only for empty speech turns; reset on valid speech
        if not restaurant_speech or not restaurant_speech.strip():
            session.attempts += 1
        else:
            session.attempts = 0
        print(f"[CALL] Attempt {session.attempts}/{session.max_attempts}", flush=True)

        lower_speech = (restaurant_speech or "").lower()

        # ✅ Check if reservation is confirmed by the restaurant
        # End ONLY when we detect clear confirmation keywords
        confirmation_keywords = [
            "ok booked",
            "confirmed",
            "reservation confirmed",
            "booking confirmed",
            "you're confirmed",
            "you're booked",
            "i have you",
            "we have you booked",
            "see you at",
            "confirmed for",
            "reserved for",
            "all set",
            "reservation is done",
            "booking is done",
            "your reservation is done",
        ]
        
        if not restaurant_speech.strip():
            print("[CALL] Empty speech detected", flush=True)
            if session.attempts >= session.max_attempts:
                agent_message = "Sorry, I couldn't hear you. Thanks so much. Goodbye."
                session.state = "FAILED"
            else:
                agent_message = "Sorry, I didn't catch that."
        elif any(phrase in lower_speech for phrase in confirmation_keywords):
            print("[CALL] Booking confirmation detected from restaurant", flush=True)
            session.state = "COMPLETE"
            agent_message = "Perfect! Thank you so much. See you soon!"
        else:
            # 🔁 Continue conversation naturally - NO attempt limit
            # The call will end when:
            # 1. Restaurant confirms (detected above)
            # 2. Other side hangs up (Twilio detects)
            # 3. Twilio timeout occurs (built-in safety)
            agent_message = generate_agent_response(session, restaurant_speech)

        print(f"\n[CALL] >>> Agent responds: '{agent_message}'\n", flush=True)
        # Generate TwiML
        base_url = _resolve_webhook_base_url(request)
        twiml = generate_twiml_response(call_sid, agent_message, base_url)
        
        # Return TwiML
        response = Response()
        response.data = twiml
        response.headers['Content-Type'] = 'text/xml'
        return response
    
    except Exception as e:
        print(f"[CALL] Error in process_call: {e}", flush=True)
        import traceback
        traceback.print_exc()
        response = Response()
        response.data = '<Response><Say voice="Polly.Joanna">Thank you, goodbye.</Say><Hangup/></Response>'
        response.headers['Content-Type'] = 'text/xml'
        return response


@call_bp.route('/call/status', methods=['POST'])
def call_status_callback():
    """
    Twilio webhook - Called when call status changes
    """
    try:
        call_sid = request.form.get('CallSid')
        call_status = request.form.get('CallStatus')
        call_duration = request.form.get('CallDuration', '0')

        print(f"[CALL] Status update: {call_sid} - {call_status} ({call_duration}s)")

        # If call completed, clean up
        if call_status in ['completed', 'failed', 'busy', 'no-answer']:
            session = cleanup_completed_call(call_sid)
            if session:
                print(f"[CALL] Final state: {session.state}")

                from app.routes.session import active_sessions

                if hasattr(session, 'session_id') and session.session_id in active_sessions:
                    booking_session = active_sessions[session.session_id]

                    if session.state == 'COMPLETE':
                        confirmation_payload = {
                            'confirmation_number': session.confirmation_number or 'PHONE_CONFIRMED',
                            'method': 'phone',
                            'call_duration': call_duration
                        }

                        booking_session['booking_status'] = 'CONFIRMED'
                        booking_session['booking_confirmation'] = confirmation_payload

                        print(f"[CALL] Booking confirmed: {confirmation_payload['confirmation_number']}")

                        # Send confirmation email
                        try:
                            booking_request = session.booking_details or {}
                            user_name = booking_request.get('customer_name') or os.getenv('USER_NAME', 'Guest')
                            user_email = booking_request.get('customer_email') or os.getenv('USER_EMAIL')
                            user_phone = booking_request.get('customer_phone') or os.getenv('USER_PHONE')

                            # write the resolved values back so email/body/session stay consistent
                            booking_request['customer_name'] = user_name
                            booking_request['customer_email'] = user_email
                            booking_request['customer_phone'] = user_phone

                            if user_email:
                                email_sent = send_booking_confirmation_email(
                                    user_name=user_name,
                                    user_email=user_email,
                                    booking_request=booking_request,
                                    confirmation=confirmation_payload
                                )

                                if email_sent:
                                    print(f"[CALL] Confirmation email sent to {user_email}")
                                    booking_session['confirmation_email_sent'] = True
                                else:
                                    print(f"[CALL] Failed to send confirmation email to {user_email}")
                                    booking_session['confirmation_email_sent'] = False
                            else:
                                print("[CALL] No customer_email found; skipping confirmation email")
                                booking_session['confirmation_email_sent'] = False

                        except Exception as email_error:
                            print(f"[CALL] Error sending confirmation email: {email_error}")
                            booking_session['confirmation_email_sent'] = False

                    else:
                        booking_session['booking_status'] = 'FAILED'
                        booking_session['booking_error'] = 'Phone booking did not receive confirmation'

        return {'status': 'received'}, 200

    except Exception as e:
        print(f"[CALL] Error in call_status_callback: {e}")
        return {'error': str(e)}, 500

@call_bp.route('/call/<call_sid>/status', methods=['GET'])
def get_call_status_api(call_sid):
    """
    Get current status of a call
    """
    try:
        status = get_call_status(call_sid)
        return status, 200
    except Exception as e:
        return {'error': str(e)}, 500


@call_bp.route('/call/test', methods=['GET'])
def test_twilio():
    """
    Test Twilio configuration
    """
    try:
        import os
        print("[CALL TEST] PWD:", os.getcwd())
        print("[CALL TEST] ENV BACKEND_URL:", os.getenv("BACKEND_URL"))
        config = {
            'twilio_configured': bool(os.getenv('TWILIO_ACCOUNT_SID') and os.getenv('TWILIO_AUTH_TOKEN')),
            'phone_number': os.getenv('TWILIO_PHONE_NUMBER', 'Not configured'),
            'backend_url': os.getenv('BACKEND_URL', 'Not configured')
        }
        
        if config['twilio_configured']:
            # Try to initialize client
            from app.services.phone_agent_service import get_twilio_client
            try:
                client = get_twilio_client()
                account = client.api.accounts(os.getenv('TWILIO_ACCOUNT_SID')).fetch()
                config['account_status'] = account.status
                config['test'] = 'SUCCESS'
            except Exception as e:
                config['test'] = f'FAILED: {str(e)}'
        else:
            config['test'] = 'FAILED: Credentials not configured'
        
        return config, 200
    
    except Exception as e:
        return {'error': str(e)}, 500
