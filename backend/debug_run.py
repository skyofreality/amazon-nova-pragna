#!/usr/bin/env python3
"""
Debug version of run.py with immediate stdout flushing
"""
import sys
import os

# Force unbuffered output
sys.stdout = os.fdopen(sys.stdout.fileno(), 'w', 0)
sys.stderr = os.fdopen(sys.stderr.fileno(), 'w', 0)

from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# Add backend directory to path
backend_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, backend_dir)

print("=" * 60)
print("STARTING BACKEND IN DEBUG MODE")
print("=" * 60)
print("")

from app import create_app
from app.config import (
    MAX_SLOT_FILLING_ATTEMPTS,
    TRANSCRIPTION_TIMEOUT,
    ENABLE_VISION_ANALYSIS,
    ENABLE_AUDIO_GENERATION,
    FALLBACK_ON_SERVICE_ERROR,
    DEBUG_MODE
)

def main():
    """Run the Flask application"""
    app = create_app()
    
    # Print startup information
    print("\n" + "="*60)
    print("Amazon Nova Restaurant Booking Backend")
    print("="*60)
    print(f"\nBackend URL: http://localhost:{os.getenv('PORT', 5000)}/api")
    print(f"Environment: {os.getenv('FLASK_ENV', 'development')}")
    print(f"Debug: {os.getenv('FLASK_DEBUG', 'False')}")
    print("\nConfiguration Checklist:")
    print(f"  ✓ AWS Access Key: {'SET' if os.getenv('AWS_ACCESS_KEY_ID') else 'NOT SET'}")
    print(f"  ✓ AWS Secret Key: {'SET' if os.getenv('AWS_SECRET_ACCESS_KEY') else 'NOT SET'}")
    print(f"  ✓ S3 Bucket: {os.getenv('S3_BUCKET_NAME', 'NOT SET')}")
    print(f"  ✓ User Name: {os.getenv('USER_NAME', 'John Doe')}")
    print(f"  ✓ User Email: {os.getenv('USER_EMAIL', 'user@example.com')}")
    print(f"  ✓ User Phone: {os.getenv('USER_PHONE', '+1-555-0123')}")
    
    print("\n⚡ TOKEN OPTIMIZATION SETTINGS (testing mode):")
    print(f"  ✓ Max Slot-Filling Attempts: {MAX_SLOT_FILLING_ATTEMPTS}")
    print(f"  ✓ Transcription Timeout: {TRANSCRIPTION_TIMEOUT}s")
    print(f"  ✓ Vision Analysis Enabled: {ENABLE_VISION_ANALYSIS}")
    print(f"  ✓ Audio Generation Enabled: {ENABLE_AUDIO_GENERATION}")
    print(f"  ✓ Fallback on Service Error: {FALLBACK_ON_SERVICE_ERROR}")
    print(f"  ✓ Debug Mode: {DEBUG_MODE}")
    
    print("\n" + "="*60 + "\n")
    print("WAITING FOR REQUESTS...")
    print("="*60 + "\n")
    
    port = int(os.getenv('PORT', 5000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=True,
        use_reloader=False
    )

if __name__ == '__main__':
    main()
