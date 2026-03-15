"""
Booking Service
Handles restaurant search and booking automation (Nova Act / Selenium / Phone Agent)
"""
import json
import requests
import logging
from app.services.nova_act_service import book_restaurant_nova_act
from app.services.phone_agent_service import initiate_restaurant_call
import re
import os

logger = logging.getLogger(__name__)


def search_restaurant(restaurant_name, location):
    """
    Search for restaurant online to get booking platforms
    
    Args:
        restaurant_name: Name of restaurant
        location: Location/area
    
    Returns:
        Dictionary with restaurant info and booking URLs
    """
    try:
        # Simulate restaurant search (in production use Google Places, OpenTable API, etc.)
        # For MVP, return mock data
        
        restaurant_info = {
            'name': restaurant_name,
            'location': location,
            'booking_url': f'https://opentable.example.com/restaurant/{restaurant_name.lower().replace(" ", "-")}',
            'platform': 'OpenTable',  # Primary booking platform
            'cuisine': 'Various',
            'rating': 4.5
        }
        
        return restaurant_info
    
    except Exception as e:
        print(f"Restaurant Search Error: {e}")
        return None


def execute_booking_automation(booking_id, restaurant_name, booking_details):
    """
    Execute automated booking using Nova Act
    
    Flow:
    1. Extract restaurant name from image (already done)
    2. Search Google Maps for restaurant
    3. Nova Act navigates and books automatically
    4. Extract confirmation
    5. Extract restaurant phone for future Twilio calls
    
    Args:
        booking_id: Unique booking ID
        restaurant_name: Name of restaurant (from vision analysis)
        booking_details: Dict with date, time, party_size
    
    Returns:
        Dictionary with booking status and confirmation
    """
    try:
        logger.info(f"Starting Nova Act booking: {restaurant_name}")
        
        # Get user details from .env
        user_name = os.getenv('USER_NAME', 'Guest')
        user_email = os.getenv('USER_EMAIL', 'user@example.com')
        user_phone = os.getenv('USER_PHONE', '+1-555-0100')
        region = os.getenv('NOVA_ACT_REGION', 'kuala-lumpur')
        
        # Extract booking details
        date = booking_details.get('date', 'Tomorrow')
        time = booking_details.get('time', '7:00 PM')
        party_size = booking_details.get('party_size', 2)
        
        logger.info(f"Booking details: Date={date}, Time={time}, Party={party_size}")
        
        # Call Nova Act service
        result = book_restaurant_nova_act(
            restaurant_name=restaurant_name,
            date=date,
            time=time,
            party_size=party_size,
            user_name=user_name,
            user_email=user_email,
            user_phone=user_phone,
            region=region
        )

        extracted_phone = result.get("restaurant_phone")
        if extracted_phone:
            logger.info("Extracted real restaurant phone: %s", extracted_phone)
        else:
            logger.info("No restaurant phone extracted from Nova Act result.")
        
        if result.get("success"):
            logger.info(f"Booking successful: {result.get('confirmation')}")
            return {
                'status': 'SUCCESS',
                'success': True,
                'confirmation': result.get('confirmation'),
                'restaurant_phone': extracted_phone,
                'extracted_restaurant_phone': extracted_phone,
                'restaurant_name': restaurant_name,
                'message': 'Reservation confirmed!'
            }
        else:
            logger.error(
                "Booking failed: %s | validation=%s",
                result.get('error'),
                result.get('validation')
            )
            
            # Fallback: Try phone booking with Twilio
            logger.info("Fallback: Attempting phone booking with Twilio")
            return {
                'status': 'FAILED_USE_PHONE',
                'success': False,
                'message': result.get('error', 'Web booking failed'),
                'confirmation': result.get('confirmation'),
                'validation': result.get('validation'),
                'fallback': 'twilio',
                'restaurant_name': restaurant_name,
                'restaurant_phone': extracted_phone,
                'extracted_restaurant_phone': extracted_phone
            }
    
    except Exception as e:
        logger.error(f"Booking error: {e}")
        return {
            'status': 'FAILED',
            'success': False,
            'message': f'Booking error: {str(e)}',
            'fallback': 'twilio'
        }


def parse_booking_confirmation(confirmation_html):
    """
    Parse confirmation details from booking platform response
    
    Args:
        confirmation_html: HTML response from booking platform
    
    Returns:
        Dictionary with confirmation details
    """
    try:
        # Extract confirmation number, time, etc.
        confirmation = {
            'confirmation_number': extract_confirmation_number(confirmation_html),
            'booking_time': 'confirmed',
            'booking_reference': extract_reference(confirmation_html)
        }
        return confirmation
    
    except Exception as e:
        print(f"Confirmation Parse Error: {e}")
        return None


def extract_confirmation_number(html):
    """Extract confirmation number from HTML"""
    patterns = [
        r'confirmation[_\s]?(?:number|code|id)[:\s]+([A-Z0-9]+)',
        r'(?:CONF|REF)[_-]?([A-Z0-9]+)'
    ]
    
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            return match.group(1)
    
    return None


def extract_reference(html):
    """Extract booking reference from HTML"""
    patterns = [
        r'reference[:\s]+([A-Z0-9]+)',
        r'booking[_\s]?id[:\s]+([A-Z0-9]+)'
    ]
    
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            return match.group(1)
    
    return None


def attempt_phone_booking(restaurant_name, restaurant_phone, booking_details, session_id):
    """
    Fallback: Attempt to book via phone call using Twilio + Nova Agent
    
    Args:
        restaurant_name: Name of restaurant
        restaurant_phone: Restaurant phone number (E.164 format)
        booking_details: Dict with date, time, party_size
        session_id: Booking session ID
    
    Returns:
        Dictionary with booking status
    """
    if not os.getenv('ENABLE_PHONE_BOOKING', 'true').lower() == 'true':
        return {
            'status': 'FAILED',
            'method': 'phone',
            'reason': 'Phone booking disabled'
        }
    
    if not restaurant_phone:
        return {
            'status': 'FAILED',
            'method': 'phone',
            'reason': 'No phone number available'
        }
    
    try:
        print(f"[BOOKING] Attempting phone booking for {restaurant_name}")
        
        # Prepare booking details for phone agent
        booking_info = {
            'restaurant_name': restaurant_name,
            'date': booking_details.get('date'),
            'time': booking_details.get('time'),
            'party_size': booking_details.get('party_size'),
            'customer_name': booking_details.get('customer_name', 'Avin Arham'),
            'customer_phone': booking_details.get('customer_phone', '+60-108284521')
        }
        
        # Initiate phone call
        call_result = initiate_restaurant_call(
            restaurant_phone,
            booking_info,
            session_id
        )
        
        if call_result.get('success'):
            print(f"[BOOKING] Phone call initiated: {call_result.get('call_sid')}")
            return {
                'status': 'SUBMITTED',
                'method': 'phone',
                'call_sid': call_result.get('call_sid'),
                'message': f'Calling {restaurant_name}...',
                'details': 'AI agent is calling restaurant to make reservation'
            }
        else:
            print(f"[BOOKING] Phone call failed: {call_result.get('error')}")
            return {
                'status': 'FAILED',
                'method': 'phone',
                'reason': call_result.get('error', 'Failed to initiate call')
            }
    
    except Exception as e:
        print(f"[BOOKING] Error in phone booking: {e}")
        return {
            'status': 'FAILED',
            'method': 'phone',
            'reason': str(e)
        }
