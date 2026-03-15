"""
Vision Service
Handles image analysis with Nova models for restaurant detection
"""
import json
from app.services.aws_service import call_nova_vision
from app.config import FALLBACK_ON_SERVICE_ERROR, DEBUG_MODE


def analyze_image_with_nova(image_bytes):
    """
    Analyze image to extract restaurant details using Nova Vision
    Falls back to mock data if Nova Vision unavailable
    """

    try:
        prompt = """
Analyze this restaurant image and extract the following.
Return ONLY valid JSON (no markdown, no explanation):

{
  "restaurant_name": "name if visible or null",
  "cuisine_type": "cuisine type if visible or null",
  "location_visible": "any location clues or null",
  "amenities": ["list of visible features"],
  "ambiance": "description of ambiance or null"
}
"""

        response_text = call_nova_vision(
            image_bytes=image_bytes,
            prompt=prompt
        )

        if not response_text:
            print("⚠️ Nova Vision unavailable, using fallback analysis")
            if FALLBACK_ON_SERVICE_ERROR:
                return _analyze_image_fallback()
            return None

        # Clean possible markdown
        response_text = response_text.strip()

        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.startswith("```"):
            response_text = response_text[3:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]

        response_text = response_text.strip()

        return json.loads(response_text)

    except json.JSONDecodeError as e:
        print(f"JSON Parse Error in image analysis: {e}")
        if FALLBACK_ON_SERVICE_ERROR:
            return _analyze_image_fallback()
        return None
    except Exception as e:
        print(f"❌ Image Analysis Error: {e}")
        print(f"💡 Using fallback image analysis")
        if FALLBACK_ON_SERVICE_ERROR:
            return _analyze_image_fallback()
        return None


def _analyze_image_fallback():
    """
    Fallback image analysis when Nova Vision unavailable
    Returns mock restaurant data for testing
    """
    return {
        "restaurant_name": "Local Restaurant",
        "cuisine_type": "Unknown",
        "location_visible": "Indoor setting",
        "amenities": ["Seating", "Lighting"],
        "ambiance": "Casual dining environment"
    }
