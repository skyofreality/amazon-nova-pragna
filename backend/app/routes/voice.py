"""
Voice Input and Slot-Filling Routes
Handles speech-to-text and dialogue management with Nova Sonic
"""
from flask import Blueprint, request, jsonify
import json
from app.services.voice_service import (
    transcribe_audio_with_nova,
    extract_booking_slots,
    generate_sonic_response,
    generate_confirmation_prompt
)
from app.routes.session import active_sessions
from app.config import MAX_SLOT_FILLING_ATTEMPTS, DEBUG_MODE

voice_bp = Blueprint('voice', __name__)


@voice_bp.route('/voice/greet', methods=['POST'])
def voice_greet():
    """
    Initial greeting from Nova Sonic
    Asks user for booking details
    
    Request: {"session_id": "uuid"}
    
    Response: {"audio": "base64_audio", "text": "greeting text"}
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        session = active_sessions[session_id]
        restaurant = session.get('restaurant_extracted', 'the restaurant')
        
        # Generate initial prompt
        greeting_text = f"I can help you book a table at {restaurant}. Please tell me what time you'd like, how many people, and any other details."
        
        # Generate audio from Nova Sonic
        audio_data = generate_sonic_response(greeting_text)
        
        return jsonify({
            'greeting_text': greeting_text,
            'audio': audio_data,
            'session_id': session_id
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@voice_bp.route('/voice/input', methods=['POST'])
def voice_input():
    """
    Process voice input from user
    Transcribe and perform slot-filling
    
    Request:
    {
        "session_id": "uuid",
        "audio_data": "base64_audio",
        "attempt": 1
    }
    
    Response:
    {
        "transcription": "what user said",
        "slots_extracted": {...},
        "slots_complete": bool,
        "response_audio": "base64_audio",
        "response_text": "what Nova says back",
        "next_question": "str or null"
    }
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        audio_data = data.get('audio_data')
        attempt = data.get('attempt', 1)
        
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        session = active_sessions[session_id]
        
        # Ensure booking_request exists and prefill restaurant from vision
        if 'booking_request' not in session or session['booking_request'] is None:
            session['booking_request'] = {}
        if session.get('restaurant_extracted') and not session['booking_request'].get('restaurant_name'):
            session['booking_request']['restaurant_name'] = session['restaurant_extracted']

        # Transcribe audio
        transcription = transcribe_audio_with_nova(audio_data)

        # Extract booking slots from transcription
        current_slots = session.get('booking_request', {})
        extracted_slots = extract_booking_slots(
            transcription,
            current_slots,
            session.get('location_metadata', 'unknown')
        )
        
        # Update session with extracted slots
        session['booking_request'].update(extracted_slots or {})
        
        # Check if all required slots are filled
        required_slots = ['restaurant_name', 'date', 'time', 'party_size']
        slots_complete = all(session['booking_request'].get(slot) for slot in required_slots)
        
        if DEBUG_MODE:
            missing_slots = [s for s in required_slots if not session['booking_request'].get(s)]
            print(f"[VOICE] Attempt {attempt}/{MAX_SLOT_FILLING_ATTEMPTS}, Missing: {missing_slots}")
        
        # Force confirmation if max attempts reached, even if slots incomplete
        if attempt >= MAX_SLOT_FILLING_ATTEMPTS and not slots_complete:
            if DEBUG_MODE:
                print(f"[VOICE] Max attempts reached. Forcing confirmation.")
            slots_complete = True  # Force to confirmation step
        
        # Generate response
        if slots_complete:
            # All slots filled - generate confirmation prompt
            response_text = generate_confirmation_prompt(session['booking_request'])
            session['status'] = 'AWAITING_CONFIRMATION'
        else:
            # Missing slots - ask for them
            missing = [s for s in required_slots if not session['booking_request'].get(s)]
            response_text = f"I need a bit more info. Can you tell me the {', '.join(missing)}?"
        
        # Generate audio response
        response_audio = generate_sonic_response(response_text)
        
        return jsonify({
            'transcription': transcription,
            'slots_extracted': extracted_slots,
            'slots_complete': slots_complete,
            'response_text': response_text,
            'response_audio': response_audio,
            'current_slots': session['booking_request'],
            'attempt': attempt
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@voice_bp.route('/voice/confirm', methods=['POST'])
def voice_confirm():
    """
    Process confirmation voice input
    User says "Yes" or "No" to booking
    
    Request:
    {
        "session_id": "uuid",
        "audio_data": "base64_audio"
    }
    
    Response:
    {
        "transcription": "yes/no",
        "confirmed": bool,
        "response_text": "str",
        "response_audio": "base64_audio"
    }
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        audio_data = data.get('audio_data')
        
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        session = active_sessions[session_id]
        
        # Transcribe confirmation
        transcription = transcribe_audio_with_nova(audio_data).lower()
        
        # Determine yes/no
        is_confirmed = any(word in transcription for word in ['yes', 'yeah', 'confirm', 'go', 'proceed'])
        is_denied = any(word in transcription for word in ['no', 'nope', 'cancel', 'change', 'wait'])
        
        if is_confirmed:
            session['status'] = 'CONFIRMED_BOOKING'
            session['booking_status'] = 'PENDING_AUTOMATION'
            response_text = "Great! I'll proceed with the booking right away."
        elif is_denied:
            session['status'] = 'AWAITING_SLOT_FILLING'
            response_text = "No problem. What would you like to change?"
        else:
            response_text = "I didn't understand. Please say Yes to confirm or No to change details."
        
        response_audio = generate_sonic_response(response_text)
        
        return jsonify({
            'transcription': transcription,
            'confirmed': is_confirmed,
            'response_text': response_text,
            'response_audio': response_audio
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@voice_bp.route('/voice/status', methods=['GET'])
def voice_status():
    """Get current voice/booking session status"""
    session_id = request.args.get('session_id')
    
    if session_id not in active_sessions:
        return jsonify({'error': 'Invalid session'}), 400
    
    session = active_sessions[session_id]
    return jsonify({
        'status': session['status'],
        'booking_request': session.get('booking_request', {}),
        'booking_status': session.get('booking_status', 'PENDING')
    }), 200
