"""
Voice Service
Handles speech synthesis and dialogue management with Nova Sonic
"""
import base64
import json
import os
import re
from app.services.aws_service import call_nova_sonic, synthesize_speech_polly
from datetime import datetime, timedelta
from app.config import TRANSCRIPTION_TIMEOUT, ENABLE_AUDIO_GENERATION, DEBUG_MODE, FALLBACK_ON_SERVICE_ERROR

from app.services.aws_service import upload_audio_to_s3, start_transcription_job, wait_and_get_transcript_text
import uuid

def transcribe_audio_with_nova(audio_data_b64):
    """
    Real STT using AWS Transcribe (audio must be WAV)
    Falls back to mock data if Transcribe unavailable
    """
    try:
        audio_bytes = base64.b64decode(audio_data_b64)

        # Upload wav to S3
        job_id = str(uuid.uuid4())[:8]
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        audio_key = f"transcribe_audio/{ts}_{job_id}.wav"

        s3_uri = upload_audio_to_s3(audio_bytes, audio_key)
        if not s3_uri:
            print("⚠️ S3 audio upload failed, using fallback transcription")
            if FALLBACK_ON_SERVICE_ERROR:
                return "I'd like a table for 2 at 8pm tomorrow"
            return "Error: audio upload failed"

        # Start Transcribe
        job_name = f"nova_booking_{ts}_{job_id}".replace("-", "_")
        ok = start_transcription_job(job_name, s3_uri, language_code="en-US")
        if not ok:
            print("⚠️ Transcribe job failed to start, using fallback transcription")
            if FALLBACK_ON_SERVICE_ERROR:
                return "I'd like a table for 2 at 8pm tomorrow"
            return "Error: transcribe start failed"

        # Wait and fetch transcript text (using configurable timeout for testing)
        text = wait_and_get_transcript_text(job_name, timeout_seconds=TRANSCRIPTION_TIMEOUT)
        if DEBUG_MODE:
            print(f"[VOICE] Transcription result: {text}")
        return text if text else "I couldn't understand that. Please try again."

    except Exception as e:
        print(f"❌ Transcription Error: {e}")
        print(f"💡 Using fallback transcription for testing")
        if FALLBACK_ON_SERVICE_ERROR:
            # Provide mock transcription to test the rest of the workflow
            return "I'd like to book a table for 2 at the Italian restaurant tomorrow at 8pm"
        return "Error in transcription"


def extract_booking_slots(user_input, current_slots=None, location='unknown'):
    """
    Extract booking information (slots) from user input using Nova Sonic
    Falls back to mock extraction if Nova unreachable
    
    Extracts:
    - restaurant_name
    - date
    - time
    - party_size
    - special_requests
    
    Args:
        user_input: User's spoken input (transcribed text)
        current_slots: Already extracted slots to update
        location: Location metadata
    
    Returns:
        Dictionary of extracted slots
    """
    if current_slots is None:
        current_slots = {}
    
    try:
        # Get today's date for context
        today = datetime.now().date()
        today_str = today.isoformat()
        
        # Create extraction prompt for Nova Sonic
        prompt = f"""You are a restaurant booking assistant. Extract booking information from the user's input.

Today's date is: {today_str}
        
User said: "{user_input}"

Already have: {json.dumps(current_slots)}

Extract and return ONLY a valid JSON object (no markdown, no extra text):
{{
  "restaurant_name": "restaurant name if mentioned or null",
  "date": "YYYY-MM-DD format if mentioned or null",
  "time": "HH:MM format if mentioned or null",
  "party_size": "number if mentioned or null",
  "special_requests": "any special requests or null"
}}

Rules:
- Parse dates relative to today which is {today_str} (e.g., "tomorrow" = {(today + timedelta(days=1)).isoformat()})
- If only month and day are given (e.g., "March 24"), use the current year {today.year}
- If the date is after today, use the current year; if before today and same year doesn't make sense, try next year
- Extract 24-hour format time (e.g., "8pm" = "20:00")
- party_size must be a string number
- Return null for missing information
- NO MARKDOWN, PLAIN JSON ONLY"""
        
        response = call_nova_sonic(prompt)
        
        if response is None:
            # Nova Sonic failed, try fallback extraction
            print("⚠️ Nova Sonic unavailable, using fallback slot extraction")
            if FALLBACK_ON_SERVICE_ERROR:
                return _extract_slots_fallback(user_input, current_slots)
            else:
                return {}
        
        if response:
            # Clean response (remove markdown code blocks if present)
            response = response.strip()
            if response.startswith('```json'):
                response = response[7:]
            if response.startswith('```'):
                response = response[3:]
            if response.endswith('```'):
                response = response[:-3]
            response = response.strip()
            
            extracted = json.loads(response)
            
            # Process extracted data
            slots = {}
            
            if extracted.get('restaurant_name'):
                slots['restaurant_name'] = extracted['restaurant_name']
            
            if extracted.get('date'):
                slots['date'] = parse_date(extracted['date'])
            
            if extracted.get('time'):
                slots['time'] = extracted['time']
            
            if extracted.get('party_size'):
                try:
                    slots['party_size'] = str(int(extracted['party_size']))
                except:
                    slots['party_size'] = extracted['party_size']
            
            if extracted.get('special_requests'):
                slots['special_requests'] = extracted['special_requests']
            
            return slots
    
    except json.JSONDecodeError as e:
        print(f"JSON Parse Error in slot extraction: {e}")
        if FALLBACK_ON_SERVICE_ERROR:
            return _extract_slots_fallback(user_input, current_slots)
        return {}
    except Exception as e:
        print(f"❌ Slot Extraction Error: {e}")
        if FALLBACK_ON_SERVICE_ERROR:
            print(f"💡 Using fallback slot extraction")
            return _extract_slots_fallback(user_input, current_slots)
        return {}
    
    return {}


def _extract_slots_fallback(user_input, current_slots):
    """
    Fallback slot extraction using simple string matching
    Used when Nova Sonic is unavailable
    """
    slots = {}
    user_lower = user_input.lower()
    
    # Simple pattern matching for fallback
    # Look for numbers (party size)
    numbers = re.findall(r'\d+', user_input)
    if numbers:
        slots['party_size'] = numbers[0]
    
    # Look for time patterns (8pm, 20:00, etc, or just "7")
    # First try patterns with am/pm or colons
    time_patterns = re.findall(r'\b\d{1,2}(?:\d{2})?\s*(?:am|pm|:00|:30)\b', user_lower)
    
    if time_patterns:
        time_str = time_patterns[0].upper()
        # Convert 8pm to 20:00
        if 'pm' in time_str and ':' not in time_str:
            hour = int(time_str.replace('pm', '').strip())
            if hour != 12:
                hour += 12
            slots['time'] = f"{hour:02d}:00"
        elif 'am' in time_str and ':' not in time_str:
            hour = int(time_str.replace('am', '').strip())
            if hour == 12:
                hour = 0  # 12am = 00:00
            slots['time'] = f"{hour:02d}:00"
        else:
            slots['time'] = time_str.replace(' ', '')
    else:
        # Fallback: Look for just a standalone hour number (e.g., "for 7" or "at 5")
        # Look for patterns like "for 7", "at 7", "around 7", etc.
        time_words_patterns = re.findall(r'(?:for|at|around|about)\s+(\d{1,2})(?:\s|$)', user_lower)
        if time_words_patterns:
            hour = int(time_words_patterns[0])
            # In restaurant booking context, assume PM for single-digit hours
            # "for 5" = 5pm (17:00), "for 8" = 8pm (20:00), "for 12" = noon (12:00)
            if 1 <= hour <= 11:  # 1-11: assume PM (add 12 to convert to 24-hr)
                slots['time'] = f"{hour + 12:02d}:00"  # 1→13:00, 5→17:00, 11→23:00
            elif hour == 12:  # 12 = noon (12:00)
                slots['time'] = "12:00"
            elif hour >= 13:  # Already in 24-hour format (13:00+)
                slots['time'] = f"{hour:02d}:00"
    
    # Look for date indicators
    if 'tomorrow' in user_lower:
        tomorrow = (datetime.now() + timedelta(days=1)).date()
        slots['date'] = tomorrow.isoformat()
    elif 'today' in user_lower:
        slots['date'] = datetime.now().date().isoformat()
    
    # Look for restaurant keywords
    restaurant_keywords = ['restaurant', 'pizza', 'italian', 'chinese', 'japanese', 'mexican', 'thai', 'french', 'indian', 'steakhouse', 'cafe', 'bistro']
    for keyword in restaurant_keywords:
        if keyword in user_lower:
            # Find the word after the keyword
            idx = user_lower.find(keyword)
            # Try to extract restaurant name context
            words = user_input.split()
            for i, word in enumerate(words):
                if keyword in word.lower():
                    if i + 1 < len(words):
                        slots['restaurant_name'] = ' '.join(words[max(0, i-1):min(len(words), i+3)])
                    break
            break
    
    return slots


def parse_date(date_str):
    """
    Parse various date formats to YYYY-MM-DD
    
    Handles:
    - "tomorrow", "today", "next monday"
    - ISO format
    - US format MM/DD/YYYY
    """
    try:
        # Try ISO format first
        if 'T' in date_str:
            return date_str.split('T')[0]
        
        if len(date_str) == 10 and date_str[4] == '-':
            return date_str  # Already YYYY-MM-DD
        
        # Handle relative dates
        today = datetime.now().date()
        if 'tomorrow' in date_str.lower():
            return (today + timedelta(days=1)).isoformat()
        if 'today' in date_str.lower():
            return today.isoformat()
        
        # Basic parsing for most formats
        return date_str
    
    except Exception as e:
        print(f"Date Parse Error: {e}")
        return date_str


def generate_sonic_response(text):
    """
    Generate response audio from text using Nova Sonic
    Falls back to placeholder if Nova unavailable
    
    Args:
        text: Text to synthesize to speech
    
    Returns:
        Base64 encoded audio or placeholder
    """
    try:
        if not ENABLE_AUDIO_GENERATION:
            # Return placeholder for testing (no Nova Sonic call = no tokens spent)
            audio_placeholder = b"AUDIO_DATA_PLACEHOLDER"
            audio_b64 = base64.b64encode(audio_placeholder).decode('utf-8')
            if DEBUG_MODE:
                print(f"[VOICE] Audio generation disabled (placeholder returned)")
            return audio_b64

        # Production: Generate speech audio using AWS Polly
        voice_id = os.getenv('TTS_VOICE', 'Joanna')
        output_format = os.getenv('TTS_OUTPUT_FORMAT', 'mp3')
        engine = os.getenv('TTS_ENGINE', 'neural')

        audio_bytes = synthesize_speech_polly(
            text=text,
            voice_id=voice_id,
            output_format=output_format,
            engine=engine
        )

        if not audio_bytes:
            print("⚠️ Polly unavailable for audio generation, using placeholder")
            audio_placeholder = b"AUDIO_DATA_PLACEHOLDER"
            audio_b64 = base64.b64encode(audio_placeholder).decode('utf-8')
            return audio_b64

        return base64.b64encode(audio_bytes).decode('utf-8')
    
    except Exception as e:
        print(f"❌ Audio Generation Error: {e}")
        print(f"💡 Returning placeholder audio")
        # Return placeholder on error
        audio_placeholder = b"AUDIO_DATA_PLACEHOLDER"
        audio_b64 = base64.b64encode(audio_placeholder).decode('utf-8')
        return audio_b64


def generate_confirmation_prompt(booking_request):
    """
    Generate confirmation message using Nova Sonic
    Falls back to template if Nova unavailable
    
    Args:
        booking_request: Dictionary with booking details
    
    Returns:
        Confirmation text from Nova
    """
    try:
        prompt = f"""You are a restaurant booking assistant. Generate a brief confirmation message.
        
Booking details:
- Restaurant: {booking_request.get('restaurant_name')}
- Date: {booking_request.get('date')}
- Time: {booking_request.get('time')}
- Party size: {booking_request.get('party_size')} people

Generate a natural, friendly confirmation message asking the user to confirm. Keep it under 20 words."""
        
        confirmation = call_nova_sonic(prompt)
        if confirmation:
            return confirmation
        
        # Fallback to template
        print("⚠️ Nova Sonic unavailable for confirmation, using template")
        return _generate_confirmation_template(booking_request)
    
    except Exception as e:
        print(f"❌ Confirmation Generation Error: {e}")
        print(f"💡 Using template confirmation")
        return _generate_confirmation_template(booking_request)


def _generate_confirmation_template(booking_request):
    """
    Fallback confirmation template
    Used when Nova Sonic is unavailable
    """
    restaurant = booking_request.get('restaurant_name', 'the restaurant')
    date = booking_request.get('date', 'ASAP')
    time = booking_request.get('time', 'your preferred time')
    party_size = booking_request.get('party_size', '1')
    
    return f"I'll book a table for {party_size} at {restaurant} on {date} at {time}. Should I proceed?"
