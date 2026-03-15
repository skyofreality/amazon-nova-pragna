"""
Image Upload and Storage Routes
Handles image capture and S3 storage
"""
from flask import Blueprint, request, jsonify
import base64
import io
import uuid
from datetime import datetime
from app.services.aws_service import upload_image_to_s3, get_s3_url
from app.services.vision_service import analyze_image_with_nova
from app.routes.session import active_sessions
from app.config import ENABLE_VISION_ANALYSIS, DEBUG_MODE

image_bp = Blueprint('image', __name__)


@image_bp.route('/image/upload', methods=['POST'])
def upload_image():
    """
    Upload image from Quest to S3
    
    Request:
    {
        "session_id": "uuid",
        "image_data": "base64_encoded_image",
        "timestamp": "ISO timestamp",
        "metadata": {
            "location_label": "str"
        }
    }
    
    Response:
    {
        "image_id": "uuid",
        "image_url": "s3_url",
        "status": "RECEIVED",
        "restaurant_extracted": "Restaurant Name or null"
    }
    """
    try:
        data = request.json
        session_id = data.get('session_id')
        image_data_b64 = data.get('image_data')
        metadata = data.get('metadata', {})
        
        # Validate session
        if session_id not in active_sessions:
            return jsonify({'error': 'Invalid session'}), 400
        
        # Decode image
        try:
            image_bytes = base64.b64decode(image_data_b64)
        except Exception:
            return jsonify({'error': 'Invalid image data'}), 400
        
        # Generate image ID
        image_id = str(uuid.uuid4())
        timestamp = datetime.utcnow().isoformat()
        
        # Upload to S3
        s3_key = f"{session_id}/{timestamp}_{image_id}.jpg"
        try:
            s3_url = upload_image_to_s3(image_bytes, s3_key)
        except Exception as e:
            print("S3 upload exception:", repr(e))
            return jsonify({'error': f'S3 upload exception: {str(e)}'}), 500

        if not s3_url:
            return jsonify({'error': 'Failed to upload to S3 (returned empty url)'}), 500

        
        # Analyze image with Nova Vision to extract restaurant info (if enabled)
        restaurant_extracted = None
        if ENABLE_VISION_ANALYSIS:
            try:
                if DEBUG_MODE:
                    print(f"[IMAGE] Vision analysis enabled. Analyzing image...")
                analysis = analyze_image_with_nova(image_bytes)
                if analysis:
                    restaurant_extracted = analysis.get('restaurant_name')
                    if DEBUG_MODE:
                        print(f"[IMAGE] Restaurant extracted: {restaurant_extracted}")
            except Exception as e:
                print(f"Vision analysis error: {e}")
                # Continue without vision analysis
        else:
            if DEBUG_MODE:
                print(f"[IMAGE] Vision analysis disabled (testing mode)")
        
        # Update session
        session = active_sessions[session_id]
        session['image_id'] = image_id
        session['image_url'] = s3_url
        session['status'] = 'IMAGE_RECEIVED'
        session['location_metadata'] = metadata.get('location_label', 'unknown')
        session['restaurant_extracted'] = restaurant_extracted

        # Prefill booking request from vision if available
        if 'booking_request' not in session or session['booking_request'] is None:
            session['booking_request'] = {}
        if restaurant_extracted and not session['booking_request'].get('restaurant_name'):
            session['booking_request']['restaurant_name'] = restaurant_extracted
        
        return jsonify({
            'image_id': image_id,
            'image_url': s3_url,
            'status': 'RECEIVED',
            'restaurant_extracted': restaurant_extracted
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@image_bp.route('/image/<image_id>', methods=['GET'])
def get_image_info(image_id):
    """Get image information"""
    # Find session with this image
    session = None
    for sid, sess in active_sessions.items():
        if sess.get('image_id') == image_id:
            session = sess
            break
    
    if not session:
        return jsonify({'error': 'Image not found'}), 404
    
    return jsonify({
        'image_id': image_id,
        'image_url': session['image_url'],
        'status': 'RECEIVED',
        'timestamp': session.get('location_metadata')
    }), 200


@image_bp.route('/image/<session_id>/preview', methods=['GET'])
def get_image_preview(session_id):
    """Get image preview for confirmation card"""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    session = active_sessions[session_id]
    if not session['image_url']:
        return jsonify({'error': 'No image in session'}), 404
    
    return jsonify({
        'image_url': session['image_url'],
        'image_id': session['image_id'],
        'restaurant_extracted': session.get('restaurant_extracted')
    }), 200
