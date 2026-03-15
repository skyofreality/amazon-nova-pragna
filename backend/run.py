#!/usr/bin/env python3
"""
Main entry point for the Amazon Nova Restaurant Booking Backend
"""
import os
import sys
from dotenv import load_dotenv
from pathlib import Path

# Fix Windows console encoding issues
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

# Load environment variables from .env
dotenv_path = Path(__file__).resolve().parents[0] / ".env"  # points to backend/.env
load_dotenv(dotenv_path=dotenv_path, override=True)

# Add backend directory to path
backend_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, backend_dir)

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
    print(f"  [*] AWS Access Key: {'SET' if os.getenv('AWS_ACCESS_KEY_ID') else 'NOT SET - Add to .env'}")
    print(f"  [*] AWS Secret Key: {'SET' if os.getenv('AWS_SECRET_ACCESS_KEY') else 'NOT SET - Add to .env'}")
    print(f"  [*] S3 Bucket: {os.getenv('S3_BUCKET_NAME', 'NOT SET - Add to .env')}")
    print(f"  [*] User Name: {os.getenv('USER_NAME', 'John Doe')}")
    print(f"  [*] User Email: {os.getenv('USER_EMAIL', 'user@example.com')}")
    print(f"  [*] User Phone: {os.getenv('USER_PHONE', '+1-555-0123')}")
    
    print("\nTOKEN OPTIMIZATION SETTINGS (testing mode):")
    print(f"  [*] Max Slot-Filling Attempts: {MAX_SLOT_FILLING_ATTEMPTS}")
    print(f"  [*] Transcription Timeout: {TRANSCRIPTION_TIMEOUT}s")
    print(f"  [*] Vision Analysis Enabled: {ENABLE_VISION_ANALYSIS}")
    print(f"  [*] Audio Generation Enabled: {ENABLE_AUDIO_GENERATION}")
    print(f"  [*] Fallback on Service Error: {FALLBACK_ON_SERVICE_ERROR}")
    print(f"  [*] Debug Mode: {DEBUG_MODE}")
    
    print("\n" + "="*60 + "\n")
    
    port = int(os.getenv('PORT', 5000))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=True,
        use_reloader=False
    )

if __name__ == '__main__':
    main()
