"""
Nova Act Service - Web Automation Restaurant Booking
Handles automated restaurant reservations using Nova Act
"""
import os
import re
import logging
from typing import Dict, Optional, Tuple
from nova_act import NovaAct

logger = logging.getLogger(__name__)


SUCCESS_SIGNALS = [
    "reservation confirmed",
    "booking confirmed",
    "your reservation is confirmed",
    "confirmation email sent",
]

FAILURE_SIGNALS = [
    "security check failed",
    "please refresh the page and try again",
    "captcha",
    "unable to complete",
    "not confirmed",
    "not able to confirm",
    "not sure if the reservation was actually confirmed",
]


def normalize_phone_number(raw_phone: str) -> Optional[str]:
    """
    Normalize a raw phone candidate into a cleaner format for storage.
    Keeps '+' if present and strips spaces, dashes, and parentheses.
    """
    if not raw_phone:
        return None

    cleaned = re.sub(r"[^\d+]", "", raw_phone.strip())
    if not cleaned:
        return None

    # Convert 00 prefix to + for international notation.
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    digits_only = re.sub(r"\D", "", cleaned)
    if len(digits_only) < 8 or len(digits_only) > 15:
        return None

    # Keep '+' only if it is a true international prefix.
    if cleaned.startswith("+"):
        return "+" + digits_only

    return digits_only


def validate_nova_act_result(nova_result_text: str) -> Tuple[bool, Optional[str], Dict[str, list]]:
    """
    Validate whether Nova Act output indicates a truly confirmed booking.

    Returns:
        (is_confirmed, reason_if_not_confirmed, matched_signals)
    """
    text = (nova_result_text or "").lower().strip()

    if not text:
        return False, "empty response from Nova Act", {
            "success": [],
            "failure": []
        }

    matched_failure = [signal for signal in FAILURE_SIGNALS if signal in text]
    matched_success = [signal for signal in SUCCESS_SIGNALS if signal in text]

    if matched_failure:
        return False, "explicit failure signals detected", {
            "success": matched_success,
            "failure": matched_failure,
        }

    if not matched_success:
        return False, "no explicit booking confirmation phrase detected", {
            "success": [],
            "failure": [],
        }

    return True, None, {
        "success": matched_success,
        "failure": [],
    }


def extract_restaurant_phone_from_booking(booking_page_html: str) -> Optional[str]:
    """
    Extract restaurant phone number from booking page
    Looks for common phone patterns in HTML
    """
    try:
        if not booking_page_html:
            return None

        # Common phone patterns seen in website text and model outputs
        phone_patterns = [
            r"tel:\s*(\+?\d[\d\-\s\(\)]{7,}\d)",
            r"phone(?: number)?[:\s]*?(\+?\d[\d\-\s\(\)]{7,}\d)",
            r"contact(?: number)?[:\s]*?(\+?\d[\d\-\s\(\)]{7,}\d)",
            r"(\+?\d[\d\-\s\(\)]{7,}\d)",
        ]

        matches: list[str] = []
        for pattern in phone_patterns:
            found = re.findall(pattern, booking_page_html, flags=re.IGNORECASE)
            if not found:
                continue

            for match in found:
                candidate = match[0] if isinstance(match, tuple) else match
                normalized = normalize_phone_number(candidate)
                if normalized:
                    matches.append(normalized)

        if not matches:
            return None

        # Prefer international numbers first.
        matches = sorted(set(matches), key=lambda x: (not x.startswith("+"), len(x)))
        return matches[0]
    except Exception as e:
        logger.warning(f"Could not extract phone number: {e}")
        return None


def search_restaurant_google_maps(restaurant_name: str, region: str = "kuala-lumpur") -> str:
    """
    Generate Google Maps search URL for restaurant
    
    Args:
        restaurant_name: Name of the restaurant
        region: Geographic region (default: kuala-lumpur)
    
    Returns:
        Google Maps URL for the restaurant
    """
    # URL encode restaurant name
    encoded_name = restaurant_name.replace(" ", "+")
    
    # Construct Google Maps search URL
    if region.lower() == "kuala-lumpur":
        maps_url = f"https://www.google.com/maps/search/{encoded_name}+Kuala+Lumpur"
    else:
        maps_url = f"https://www.google.com/maps/search/{encoded_name}+{region}"
    
    return maps_url


def book_restaurant_nova_act(
    restaurant_name: str,
    date: str,
    time: str,
    party_size: int,
    user_name: str = None,
    user_email: str = None,
    user_phone: str = None,
    region: str = "kuala-lumpur"
) -> Dict:
    """
    Automate restaurant booking using Nova Act
    
    Args:
        restaurant_name: Name of restaurant (extracted from image)
        date: Reservation date (e.g., "March 20, 2026")
        time: Reservation time (e.g., "7:00 PM")
        party_size: Number of people
        user_name: User name (from .env if not provided)
        user_email: User email (from .env if not provided)
        user_phone: User phone (from .env if not provided)
        region: Geographic region for search
    
    Returns:
        Dict with success status, confirmation details, and restaurant phone
    """
    
    # Get user details from .env if not provided
    if not user_name:
        user_name = os.getenv('USER_NAME', 'Guest')
    if not user_email:
        user_email = os.getenv('USER_EMAIL', 'user@example.com')
    if not user_phone:
        user_phone = os.getenv('USER_PHONE', '+1-555-0100')
    
    # Get Nova Act API key
    api_key = os.getenv('NOVA_ACT_API_KEY')
    if not api_key or api_key == 'YOUR_NOVA_ACT_API_KEY_HERE':
        logger.error("Nova Act API key not configured in .env")
        return {
            "success": False,
            "error": "Nova Act API key not configured",
            "restaurant_phone": None,
            "confirmation": None
        }
    
    try:
        pre_extracted_phone = None

        # Set API key
        os.environ["NOVA_ACT_API_KEY"] = api_key
        os.environ["NOVA_ACT_BROWSER_ARGS"] = "--remote-debugging-port=9222"
        
        # Generate Google Maps URL
        maps_url = search_restaurant_google_maps(restaurant_name, region)
        logger.info(f"Searching restaurant: {restaurant_name} at {maps_url}")
        
        # Initialize Nova Act
        headless_env = os.getenv('NOVA_ACT_HEADLESS', 'true').lower()
        is_headless = headless_env == 'true'
        logger.info(f"Nova Act headless mode: {is_headless} (from env: {headless_env})")
        
        nova = NovaAct(
            starting_page=maps_url,
            headless=is_headless,
            tty=False
        )
        
        # Start browser session
        nova.start()
        logger.info("Nova Act browser session started")

        # Non-blocking pre-step: try extracting restaurant phone first.
        # This should not disrupt booking flow if it fails or finds nothing.
        phone_probe_task = f"""
        You are on Google Maps for {restaurant_name} in {region.replace('-', ' ')}.
        Before booking, quickly look for the restaurant's public contact phone number.
        Do NOT start booking in this step.

        Return exactly one line:
        - If found: Restaurant Phone: <number>
        - If not found: Restaurant Phone: NOT_FOUND
        """
        try:
            logger.info("Pre-check: attempting restaurant phone extraction before booking")
            phone_probe_result = nova.act(phone_probe_task)
            phone_probe_text = str(phone_probe_result) if phone_probe_result else ""
            pre_extracted_phone = extract_restaurant_phone_from_booking(phone_probe_text)

            if pre_extracted_phone:
                logger.info("Pre-check extracted restaurant phone: %s", pre_extracted_phone)
            else:
                logger.info("Pre-check did not find a restaurant phone. Continuing booking flow.")
        except Exception as precheck_error:
            logger.warning(
                "Pre-check phone extraction failed (%s). Continuing booking flow.",
                precheck_error
            )
        
        # Create booking task
        task = f"""
        Find and book a table at {restaurant_name} in {region.replace('-', ' ')}.
        
        Reservation Details:
        - Date: {date}
        - Time: {time}
        - Party Size: {party_size} people
        - Name: {user_name}
        - Email: {user_email}
        - Phone: {user_phone}
        
        Instructions:
        1. Look for 'Reserve a table' or 'Book a table' button on Google Maps
        2. If you do not find above button go to Linktree link.
        3. If Linktree take you to sign up page close that tab and go to previous tab. 
        2. Navigate to the restaurant's booking page
        3. Fill out the reservation form with the provided details
        4. Accept terms & conditions if required
        5. Complete the reservation
        6. Capture the confirmation message
        7. If you reach the restaurant's website, try to extract their phone number
        8. In your final output, include: "Restaurant Phone: <number>" when available

        Return ONLY the confirmation message and any details that confirm the booking was successful.
        """
        
        logger.info(f"Executing booking task for {restaurant_name}")
        result = nova.act(task)
        
        # Extract confirmation from result
        confirmation_text = str(result) if result else "Booking completed"
        logger.info(f"Booking result: {confirmation_text}")

        is_confirmed, validation_reason, matched_signals = validate_nova_act_result(confirmation_text)
        if not is_confirmed:
            logger.warning(
                "Nova Act result did not pass confirmation validation: %s | matches=%s",
                validation_reason,
                matched_signals,
            )

            # Try to extract restaurant phone from returned text for fallback phone booking.
            restaurant_phone = extract_restaurant_phone_from_booking(confirmation_text)
            if not restaurant_phone:
                restaurant_phone = pre_extracted_phone
            if not restaurant_phone:
                restaurant_phone = get_restaurant_phone_from_google_maps(restaurant_name)

            nova.stop()
            logger.info("Nova Act session ended")
            return {
                "success": False,
                "error": f"Nova Act did not confirm booking: {validation_reason}",
                "confirmation": confirmation_text,
                "restaurant_phone": restaurant_phone,
                "validation": matched_signals,
            }
        
        # Try to extract restaurant phone from Nova output
        restaurant_phone = extract_restaurant_phone_from_booking(confirmation_text)
        if not restaurant_phone:
            restaurant_phone = pre_extracted_phone
        if not restaurant_phone:
            # Secondary lookup path if not present in Nova output text
            restaurant_phone = get_restaurant_phone_from_google_maps(restaurant_name)

        if restaurant_phone:
            logger.info("Extracted restaurant phone for future use: %s", restaurant_phone)
        else:
            logger.info("No restaurant phone extracted from this run.")
        
        # Stop Nova Act session
        nova.stop()
        logger.info("Nova Act session ended")
        
        return {
            "success": True,
            "confirmation": confirmation_text,
            "restaurant_phone": restaurant_phone,
            "restaurant_name": restaurant_name,
            "date": date,
            "time": time,
            "party_size": party_size,
            "validation": matched_signals,
        }
        
    except Exception as e:
        logger.error(f"Nova Act booking failed: {e}")
        try:
            nova.stop()
        except:
            pass
        
        return {
            "success": False,
            "error": str(e),
            "confirmation": None,
            "restaurant_phone": pre_extracted_phone if 'pre_extracted_phone' in locals() else None
        }


def get_restaurant_phone_from_google_maps(restaurant_name: str) -> Optional[str]:
    """
    Bonus: Extract restaurant phone from Google Maps
    Can be used for Twilio calling as fallback
    """
    try:
        import requests
        from bs4 import BeautifulSoup
        
        # This is a simplified version - in production, you'd use Google Maps API
        url = search_restaurant_google_maps(restaurant_name)
        headers = {'User-Agent': 'Mozilla/5.0'}
        
        response = requests.get(url, headers=headers, timeout=5)
        if response.status_code == 200:
            phone = extract_restaurant_phone_from_booking(response.text)
            return phone
    except Exception as e:
        logger.warning(f"Could not extract phone via requests: {e}")
    
    return None
