# Amazon Nova Restaurant Booking Backend Setup

## Prerequisites

- Python 3.8+
- AWS Account with:
  - Bedrock access (for Nova Sonic & Nova Act models)
  - S3 bucket for image storage
  - Access keys configured locally
- pip or conda

## Installation

### 1. Install Python Dependencies

```bash
cd backend
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and update with your credentials:

```bash
cp .env.example .env
```

Edit `.env` and add your configuration:

```
# AWS Configuration
AWS_ACCESS_KEY_ID=your_aws_access_key_here
AWS_SECRET_ACCESS_KEY=your_aws_secret_key_here
AWS_REGION=us-east-1

# S3 Configuration
S3_BUCKET_NAME=your-bucket-name-for-images
S3_REGION=us-east-1

# Bedrock Configuration (for Nova models)
BEDROCK_REGION=us-east-1

# Email Configuration (for booking confirmations)
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SENDER_EMAIL=your_email@gmail.com
SENDER_PASSWORD=your_app_password

# User Constants (Hardcoded for MVP)
USER_NAME=John Doe
USER_EMAIL=john@example.com
USER_PHONE=+1-555-0123

# Server Configuration
FLASK_ENV=development
FLASK_DEBUG=True
PORT=5000
```

### 3. AWS Configuration

#### Enable Bedrock Models

```bash
# Check available Bedrock models
aws bedrock list-foundation-models --region us-east-1
```

We use:

- `amazon.nova-micro-v1:0` - Nova Sonic (Lightweight, fast)
- `amazon.nova-act-v1:0` - Nova Act (Web automation)

#### Create S3 Bucket

```bash
aws s3 mb s3://your-bucket-name --region us-east-1
```

#### Set AWS Credentials

```bash
# Option 1: AWS CLI Configuration
aws configure

# Option 2: Export environment variables
export AWS_ACCESS_KEY_ID=your_key
export AWS_SECRET_ACCESS_KEY=your_secret
```

## Running the Backend

```bash
python run.py
```

The server will start on `http://localhost:5000`

## API Endpoints

### Session Management

- `POST /api/session/start` - Initialize new session
- `GET /api/session/<session_id>` - Get session details
- `GET /api/session/<session_id>/status` - Get session status

### Image Processing

- `POST /api/image/upload` - Upload captured image to S3
- `GET /api/image/<session_id>/preview` - Get image preview

### Voice Interaction

- `POST /api/voice/greet` - Get initial greeting from Nova Sonic
- `POST /api/voice/input` - Process voice input and slot-filling
- `POST /api/voice/confirm` - Process confirmation (Yes/No)

### Booking

- `POST /api/booking/execute` - Execute automated booking with Nova Act
- `POST /api/booking/confirm` - Finalize booking and send confirmation email

## Testing with CURL

### Start Session

```bash
curl -X POST http://localhost:5000/api/session/start \
  -H "Content-Type: application/json"
```

### Upload Image (Example with base64)

```bash
# Encode a test image to base64 first
cat test_image.jpg | base64 | tr -d '\n' > image_b64.txt

curl -X POST http://localhost:5000/api/image/upload \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "your_session_id",
    "image_data": "YOUR_BASE64_IMAGE_HERE",
    "metadata": {"location_label": "Manhattan"}
  }'
```

## Troubleshooting

### AWS Authentication Error

- Verify AWS credentials in `.env`
- Check IAM permissions for Bedrock and S3
- Ensure Bedrock is available in your region

### Email Send Failed

- Use app-specific password for Gmail (not regular password)
- Enable "Less secure app access" for older Gmail accounts
- Check SMTP credentials in `.env`

### Model Not Found

- Verify Nova models are enabled in Bedrock console
- Check region settings match configuration

## Environment Variables Reference

| Variable              | Purpose                        | Example                                  |
| --------------------- | ------------------------------ | ---------------------------------------- |
| AWS_ACCESS_KEY_ID     | AWS credentials                | AKIAIOSFODNN7EXAMPLE                     |
| AWS_SECRET_ACCESS_KEY | AWS credentials                | wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY |
| AWS_REGION            | AWS region for Bedrock         | us-east-1                                |
| S3_BUCKET_NAME        | Image storage bucket           | nova-restaurant-bookings                 |
| S3_REGION             | S3 bucket region               | us-east-1                                |
| BEDROCK_REGION        | Bedrock model region           | us-east-1                                |
| SMTP_SERVER           | Email SMTP server              | smtp.gmail.com                           |
| SMTP_PORT             | SMTP port                      | 587                                      |
| SENDER_EMAIL          | Email sender address           | bot@example.com                          |
| SENDER_PASSWORD       | Email password or app password | app_password_here                        |
| USER_NAME             | Default user name              | John Doe                                 |
| USER_EMAIL            | Default user email             | user@example.com                         |
| USER_PHONE            | Default user phone             | +1-555-0123                              |
| FLASK_ENV             | Environment type               | development                              |
| FLASK_DEBUG           | Debug mode                     | True                                     |
| PORT                  | Server port                    | 5000                                     |

## Models Used

### Amazon Nova Sonic (amazon.nova-micro-v1:0)

- **Purpose**: Voice interaction and slot-filling
- **Optimized for**: Real-time conversational AI
- **Use Cases**:
  - Transcribing user voice input
  - Extracting booking slots (date, time, party size)
  - Confirming booking details
  - Generating natural responses

### Amazon Nova Act (amazon.nova-act-v1:0)

- **Purpose**: Web automation and booking
- **Optimized for**: Function calling and structured actions
- **Use Cases**:
  - Autonomous navigation to booking platforms
  - Filling form fields with reservation details
  - Extracting confirmation numbers
  - Capturing booking confirmations

## Project Structure

```
backend/
├── app/
│   ├── __init__.py              # Flask app factory
│   ├── routes/
│   │   ├── session.py           # Session management endpoints
│   │   ├── image.py             # Image upload endpoints
│   │   ├── voice.py             # Voice interaction endpoints
│   │   └── booking.py           # Booking automation endpoints
│   ├── services/
│   │   ├── aws_service.py       # AWS Bedrock integration
│   │   ├── voice_service.py     # Voice processing and slot-filling
│   │   ├── vision_service.py    # Image analysis
│   │   ├── booking_service.py   # Booking automation logic
│   │   └── email_service.py     # Email confirmation
│   └── utils/
│       └── (utility functions)
├── run.py                        # Application entry point
├── requirements.txt              # Python dependencies
├── .env.example                  # Environment template
└── README.md                     # This file
```

## Next Steps

1. **Configure AWS credentials** in `.env`
2. **Create S3 bucket** for image storage
3. **Enable Bedrock** and verify Nova models
4. **Set up Gmail** for email confirmations
5. **Start the backend**: `python run.py`
6. **Configure Quest client** with backend URL
7. **Test the workflow** end-to-end
