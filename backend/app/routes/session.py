"""
Session Management Routes
Handles session creation and lifecycle
"""
from flask import Blueprint, jsonify, request
import uuid
import os
from datetime import datetime, timedelta

session_bp = Blueprint('session', __name__)

# In-memory session store (in production use Redis/database)
active_sessions = {}

@session_bp.route('/session/start', methods=['POST'])
def start_session():
    """
    Initialize a new session
    
    Response:
    {
        "session_id": "uuid",
        "status": "INITIALIZED",
        "created_at": "timestamp"
    }
    """
    try:
        session_id = str(uuid.uuid4())
        
        # Store session metadata
        active_sessions[session_id] = {
            'session_id': session_id,
            'created_at': datetime.utcnow().isoformat(),
            'expires_at': (datetime.utcnow() + timedelta(hours=24)).isoformat(),
            'image_id': None,
            'image_url': None,
            'booking_request': {},
            'status': 'INITIALIZED'
        }
        
        return jsonify({
            'session_id': session_id,
            'status': 'INITIALIZED',
            'message': 'Session created successfully'
        }), 200
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@session_bp.route('/session/<session_id>', methods=['GET'])
def get_session(session_id):
    """Get session details and current state"""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    return jsonify(active_sessions[session_id]), 200


@session_bp.route('/session/<session_id>/status', methods=['GET'])
def get_session_status(session_id):
    """Get current session status"""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    session = active_sessions[session_id]
    return jsonify({
        'session_id': session_id,
        'status': session['status'],
        'image_received': session['image_id'] is not None,
        'booking_status': session.get('booking_status', 'PENDING')
    }), 200


@session_bp.route('/session/<session_id>/update', methods=['POST'])
def update_session(session_id):
    """Update session state (for internal use)"""
    if session_id not in active_sessions:
        return jsonify({'error': 'Session not found'}), 404
    
    data = request.json
    session = active_sessions[session_id]
    
    # Update allowed fields
    for key in ['status', 'image_id', 'image_url', 'booking_request', 'booking_status']:
        if key in data:
            session[key] = data[key]
    
    return jsonify({'success': True, 'session': session}), 200
