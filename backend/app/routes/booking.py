"""
Booking Automation Routes
Handles Nova Act web automation
"""


from flask import Blueprint, request, jsonify
import json
from app.services.booking_service import (
    execute_booking_automation,
    search_restaurant,
    parse_booking_confirmation,
    attempt_phone_booking
)
from app.services.email_service import send_booking_confirmation_email
from app.routes.session import active_sessions
from app.config import ENABLE_PHONE_BOOKING
import os

booking_bp = Blueprint('booking', __name__)


@booking_bp.route('/booking/execute', methods=['POST'])
def execute_booking():
    """
    Execute automated booking using Nova Act
    
    Request: {
        "session_id": "uuid",
        "restaurant_name": "Restaurant from vision analysis",
        "date": "Booking date",
        "time": "Booking time",
        "party_size": int
    }
    
    Response:
    {
        "booking_id": "str",
        "status": "SUCCESS|FAILED|FAILED_USE_PHONE",
        "confirmation": "str or null",
        "restaurant_phone": "for fallback Twilio"
    }
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        session = active_sessions[session_id]
        
        # Get booking details either from session or request
        restaurant_name = data.get('restaurant_name') or session.get('booking_request', {}).get('restaurant_name')
        date = data.get('date') or session.get('booking_request', {}).get('date')
        time = data.get('time') or session.get('booking_request', {}).get('time')
        party_size = data.get('party_size') or session.get('booking_request', {}).get('party_size')
        
        # Validate required fields
        if not all([restaurant_name, date, time, party_size]):
            return jsonify({
                'error': 'Missing booking details',
                'required': ['restaurant_name', 'date', 'time', 'party_size']
            }), 400
        
        # Initialize booking ID
        booking_id = f"BOOK_{session_id[:8]}"
        session['booking_id'] = booking_id
        session['booking_status'] = 'IN_PROGRESS'
        
        # Prepare booking details
        booking_details = {
            'date': date,
            'time': time,
            'party_size': party_size
        }
        
        print(f"[BOOKING] Starting Nova Act automation for {restaurant_name}")
        print(f"[BOOKING] Details: {date} at {time} for {party_size} people")
        
        # Execute automation with Nova Act
        result = execute_booking_automation(booking_id, restaurant_name, booking_details)
        
        # Update session with result
        session['booking_status'] = result.get('status', 'FAILED')
        session['booking_confirmation'] = result.get('confirmation')
        session['restaurant_phone'] = result.get('restaurant_phone')  # For Twilio fallback
        session['extracted_restaurant_phone'] = result.get('restaurant_phone')

        if result.get('restaurant_phone'):
            print(f"[BOOKING] Extracted real restaurant phone: {result.get('restaurant_phone')}")
        else:
            print("[BOOKING] No real restaurant phone extracted from Nova Act output.")
        
        # Check if we need to fallback to Twilio
        if result.get('status') == 'FAILED_USE_PHONE':
            print(f"[BOOKING] Web booking failed, attempting Twilio fallback")

            extracted_restaurant_phone = result.get('restaurant_phone')
            enable_real_restaurant_calls = os.getenv('ENABLE_REAL_RESTAURANT_CALLS', 'false').lower() == 'true'
            fallback_verified_phone = os.getenv('YOUR_PHONE_NUMBER')

            if enable_real_restaurant_calls and extracted_restaurant_phone:
                restaurant_phone = extracted_restaurant_phone
            else:
                # Keep existing hackathon flow by default: call verified number.
                restaurant_phone = fallback_verified_phone or extracted_restaurant_phone

            print(f"[BOOKING] Twilio call target phone: {restaurant_phone}")
            phone_result = None

            if ENABLE_PHONE_BOOKING and restaurant_phone:
                phone_result = attempt_phone_booking(
                    restaurant_name=restaurant_name,
                    restaurant_phone=restaurant_phone,
                    booking_details=booking_details,
                    session_id=session_id
                )

                if phone_result.get('status') == 'SUBMITTED':
                    session['booking_status'] = 'CALL_IN_PROGRESS'
                    session['restaurant_phone'] = restaurant_phone
                    session['call_sid'] = phone_result.get('call_sid')
                else:
                    session['booking_status'] = 'FAILED'

            return jsonify({
                'booking_id': booking_id,
                'status': result['status'],
                'restaurant': restaurant_name,
                'error': result.get('message'),
                'message': result.get('message'),
                'confirmation': result.get('confirmation'),
                'validation': result.get('validation'),
                'fallback': 'twilio',
                'restaurant_phone': restaurant_phone,
                'extracted_restaurant_phone': extracted_restaurant_phone,
                'call_suggestion': "Would you like us to call the restaurant to book?",
                'call_result': phone_result,
                'call_status': phone_result.get('status') if phone_result else None,
                'response_text': "Let me call the restaurant to finalize your reservation." if phone_result and phone_result.get('status') == 'SUBMITTED' else "Let me call the restaurant to book your table."
            }), 200
        
        # Success case
        if result.get('success'):
            print(f"[BOOKING] Nova Act booking successful!")
            # Send confirmation email, but never let email issues fail booking success.
            user_name = os.getenv('USER_NAME', 'Guest')
            user_email = os.getenv('USER_EMAIL', 'user@example.com')
            booking_request = {
                'restaurant_name': restaurant_name,
                'date': date,
                'time': time,
                'party_size': party_size,
            }

            email_sent = False
            try:
                email_sent = send_booking_confirmation_email(
                    user_name=user_name,
                    user_email=user_email,
                    booking_request=booking_request,
                    confirmation=result.get('confirmation')
                )
            except Exception as e:
                print(f"[BOOKING] Non-fatal email send failure: {e}")
                email_sent = False
            
            return jsonify({
                'booking_id': booking_id,
                'status': result['status'],
                'restaurant': restaurant_name,
                'confirmation': result.get('confirmation'),
                'restaurant_phone': result.get('restaurant_phone'),
                'date': date,
                'time': time,
                'confirmation_email_sent': email_sent,
                'message': 'Reservation confirmed and email sent!' if email_sent else 'Reservation confirmed, but email could not be sent.'
            }), 200
        
        # Failed case
        else:
            print(f"[BOOKING] Booking failed: {result.get('message')}")
            return jsonify({
                'booking_id': booking_id,
                'status': result['status'],
                'restaurant': restaurant_name,
                'error': result.get('message'),
                'fallback': result.get('fallback', 'twilio')
            }), 200
    
    except Exception as e:
        print(f"[BOOKING] Error: {e}")
        return jsonify({'error': str(e)}), 500


@booking_bp.route('/booking/<booking_id>/status', methods=['GET'])
def booking_status(booking_id):
    """Get booking automation status"""
    session_id = request.args.get('session_id')
    
    if session_id not in active_sessions:
        return jsonify({'error': 'Invalid session'}), 400
    
    session = active_sessions[session_id]
    
    return jsonify({
        'booking_id': booking_id,
        'status': session.get('booking_status', 'PENDING'),
        'confirmation': session.get('booking_confirmation'),
        'request': session.get('booking_request')
    }), 200


@booking_bp.route('/booking/confirm', methods=['POST'])
def confirm_booking():
    """
    Finalize booking and send confirmation email
    
    Request:
    {
        "session_id": "uuid",
        "confirmation_details": {...}
    }
    
    Response:
    {
        "booking_id": "str",
        "status": "CONFIRMED",
        "confirmation_email_sent": bool,
        "user_email": "str"
    }
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        session = active_sessions[session_id]
        
        # Prepare confirmation email
        booking_request = session.get('booking_request', {})
        user_name = os.getenv('USER_NAME', 'Guest')
        user_email = os.getenv('USER_EMAIL', 'user@example.com')
        user_phone = os.getenv('USER_PHONE', '+1-555-0123')
        
        current_status = session.get('booking_status', 'PENDING')
        confirmation = session.get('booking_confirmation')

        if current_status not in ['SUCCESS', 'CONFIRMED']:
            return jsonify({
                'booking_id': session.get('booking_id'),
                'status': 'PENDING',
                'confirmation_email_sent': False,
                'user_email': user_email,
                'user_name': user_name,
                'user_phone': user_phone,
                'booking_details': booking_request,
                'message': 'Booking is not confirmed yet.'
            }), 200

        # Normalize confirmation into dict form
        if isinstance(confirmation, str):
            confirmation = parse_booking_confirmation(confirmation)
        elif confirmation is None:
            confirmation = {}

        email_sent = False
        try:
            email_sent = send_booking_confirmation_email(
                user_name=user_name,
                user_email=user_email,
                booking_request=booking_request,
                confirmation=confirmation
            )
        except Exception as e:
            print(f"[BOOKING] Non-fatal email send failure: {e}")
            email_sent = False

        # Update session
        session['booking_status'] = 'CONFIRMED'
        session['confirmation_email_sent'] = email_sent

        return jsonify({
            'booking_id': session.get('booking_id'),
            'status': 'CONFIRMED',
            'confirmation_email_sent': email_sent,
            'user_email': user_email,
            'user_name': user_name,
            'user_phone': user_phone,
            'booking_details': booking_request
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def update_session_booking_status(session_id, status, details=None):
    """Helper to update booking status"""
    if session_id in active_sessions:
        session = active_sessions[session_id]
        session['booking_status'] = status
        if details:
            session['booking_details'] = details
