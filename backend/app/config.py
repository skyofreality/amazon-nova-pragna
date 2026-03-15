"""
Configuration for token optimization during testing
Controls max attempts, timeouts, and feature enablement

TESTING MODE: Real features enabled with smart token optimization
- Features are ENABLED to test actual functionality
- Token usage is optimized by reducing retry loops and timeouts
- Errors will be visible for debugging
"""

# ==================== TOKEN OPTIMIZATION SETTINGS ====================

# Maximum number of slot-filling attempts before forcing confirmation
# TESTING: 2 (faster feedback, lower token usage than 3)
# PRODUCTION: 3 (full user experience)
MAX_SLOT_FILLING_ATTEMPTS = 2

# Timeout for AWS Transcribe completion (seconds)
# TESTING: 20 (faster feedback, avoids long waits on errors)
# PRODUCTION: 60 (allows more time for transcription)
TRANSCRIPTION_TIMEOUT = 20

# Enable vision analysis on image upload (Nova Vision calls)
# TESTING: True (test real features)
# PRODUCTION: True (production feature)
ENABLE_VISION_ANALYSIS = True

# Enable audio generation (Nova Sonic speech synthesis)
# TESTING: True (test real features)
# PRODUCTION: True (production feature with AWS Polly)
ENABLE_AUDIO_GENERATION = True

# Booking automation retry attempts
# TESTING: 1 (fail fast on errors, see what breaks)
# PRODUCTION: 2-3 (resilience for production)
BOOKING_AUTOMATION_RETRIES = 1

# ==================== ERROR HANDLING ====================

# Return mock data when services fail (prevents app from breaking on errors)
# TESTING: True (see errors but keep app running)
# PRODUCTION: False (fail explicitly for monitoring)
FALLBACK_ON_SERVICE_ERROR = True

# ==================== PHONE BOOKING (TWILIO) ====================

# Enable phone-based booking with Twilio + Nova Agent
# Triggers when Selenium booking fails or restaurant has no online booking
ENABLE_PHONE_BOOKING = True

# Timeout waiting for phone call to complete (seconds)
# TESTING: 120 (2 minutes - reasonable for real call)
# PRODUCTION: 300 (5 minutes)
PHONE_BOOKING_TIMEOUT = 120

# Maximum call duration (seconds) before auto-hangup
PHONE_MAX_DURATION = 300  # 5 minutes

# ==================== DEBUG AND LOGGING ====================

# Enable detailed logging
DEBUG_MODE = True

# Print configuration on startup
PRINT_CONFIG_ON_STARTUP = True
