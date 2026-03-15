"""
AWS Service Integration
Handles S3, Bedrock (Nova models), and related AWS services
"""
import boto3
import os
import json
from botocore.exceptions import ClientError


# Keep lightweight error state for callers that need graceful degradation.
_last_nova_sonic_error_code = None


def get_last_nova_sonic_error_code():
    """Return the last Bedrock/Nova Sonic error code, if any."""
    return _last_nova_sonic_error_code

# Helper function to create AWS credentials dict with optional session token
def _get_boto_credentials():
    """
    Create credentials dict for boto3
    Supports both permanent (regular AWS) and temporary (Innovation Sandbox) credentials
    """
    creds = {
        'aws_access_key_id': os.getenv('AWS_ACCESS_KEY_ID'),
        'aws_secret_access_key': os.getenv('AWS_SECRET_ACCESS_KEY')
    }
    
    # Add session token if using Innovation Sandbox
    session_token = os.getenv('AWS_SESSION_TOKEN')
    if session_token:
        creds['aws_session_token'] = session_token
    
    return creds

# Initialize AWS clients with proper credential handling
_creds = _get_boto_credentials()

s3_client = boto3.client(
    's3',
    region_name=os.getenv('AWS_REGION', 'us-east-1'),
    **_creds
)

polly_client = boto3.client(
    'polly',
    region_name=os.getenv('AWS_REGION', 'us-east-1'),
    **_creds
)

bedrock_client = boto3.client(
    'bedrock-runtime',
    region_name=os.getenv('BEDROCK_REGION', 'us-east-1'),
    **_creds
)

transcribe_client = boto3.client(
    "transcribe",
    region_name=os.getenv("AWS_REGION", "us-east-1"),
    **_creds
)

def _msg(role, text):
    return {"role": role, "content": [{"text": text}]}


def upload_image_to_s3(image_bytes, s3_key):
    """
    Upload image bytes to S3
    
    Args:
        image_bytes: Binary image data
        s3_key: S3 object key (path)
    
    Returns:
        S3 URL or None if upload fails
    """
    try:
        bucket_name = os.getenv('S3_BUCKET_NAME')
        
        s3_client.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=image_bytes,
            ContentType='image/jpeg'
        )
        
        # Generate S3 URL
        s3_url = f"https://{bucket_name}.s3.{os.getenv('AWS_REGION', 'us-east-1')}.amazonaws.com/{s3_key}"
        return s3_url
    
    except ClientError as e:
        print(f"S3 Upload Error: {e}")
        return None


def get_s3_url(s3_key):
    """Get S3 URL for a given key"""
    bucket_name = os.getenv('S3_BUCKET_NAME')
    region = os.getenv('AWS_REGION', 'us-east-1')
    return f"https://{bucket_name}.s3.{region}.amazonaws.com/{s3_key}"


def call_nova_sonic(prompt, system_prompt=None):
    global _last_nova_sonic_error_code
    try:
        _last_nova_sonic_error_code = None
        model_id = "amazon.nova-micro-v1:0"

        # Build the request body for invoke_model
        body = {
            "messages": [
                {
                    "role": "user",
                    "content": [{"text": prompt}]
                }
            ],
            "inferenceConfig": {
                "maxTokens": 500,
                "temperature": 0.4,
                "topP": 0.9
            }
        }
        
        # Add system prompt if provided
        if system_prompt:
            body["system"] = [{"text": system_prompt}]

        # Call invoke_model with JSON payload
        response = bedrock_client.invoke_model(
            modelId=model_id,
            body=json.dumps(body)
        )

        # Parse response
        response_body = json.loads(response['body'].read().decode('utf-8'))
        
        # Handle different response formats
        if "output" in response_body:
            return response_body["output"]["message"]["content"][0]["text"]
        elif "content" in response_body:
            # Alternate format
            return response_body["content"][0]["text"]
        else:
            # Last resort - return the whole thing if it's a string
            print(f"Unexpected response format: {response_body}")
            return None

    except ClientError as e:
        _last_nova_sonic_error_code = e.response.get('Error', {}).get('Code')
        print(f"Nova Sonic Error: {e}")
        return None
    except Exception as e:
        print(f"Nova Sonic Error: {e}")
        import traceback
        traceback.print_exc()
        return None


def call_nova_sonic_conversation(conversation_history, system_prompt=None):
    """
    Call Nova Sonic with multi-turn conversation history.

    Expected input conversation_history:
    - either phone-style items: {"role": "agent"/"restaurant", "message": "..."}
    - or already-normalized items: {"role": "user"/"assistant", "content": "..."} or {"role": "...", "content": [{"text": "..."}]}

    Bedrock requirements:
    - first message must be "user"
    - final message should be "user" when asking model to generate assistant reply
    """
    global _last_nova_sonic_error_code

    try:
        _last_nova_sonic_error_code = None
        model_id = "amazon.nova-micro-v1:0"

        normalized = []

        for exchange in conversation_history:
            role = exchange.get("role")
            text = None

            # Case 1: phone-agent style format
            if "message" in exchange:
                text = (exchange.get("message") or "").strip()

                if role == "restaurant":
                    bedrock_role = "user"
                elif role == "agent":
                    bedrock_role = "assistant"
                elif role in ("user", "assistant"):
                    bedrock_role = role
                else:
                    continue

            # Case 2: already-normalized format
            elif "content" in exchange:
                bedrock_role = role

                content = exchange.get("content")
                if isinstance(content, str):
                    text = content.strip()
                elif isinstance(content, list):
                    parts = []
                    for item in content:
                        if isinstance(item, dict) and "text" in item and item["text"]:
                            parts.append(str(item["text"]).strip())
                    text = " ".join(p for p in parts if p).strip()

                if bedrock_role not in ("user", "assistant"):
                    continue

            else:
                continue

            if not text:
                continue

            normalized.append({
                "role": bedrock_role,
                "text": text
            })

        if not normalized:
            print("[NOVA SONIC] Error: No valid messages in history")
            return None

        # Bedrock requires FIRST message to be user
        while normalized and normalized[0]["role"] != "user":
            print("[NOVA SONIC] Dropping leading assistant message to satisfy Bedrock")
            normalized.pop(0)

        if not normalized:
            print("[NOVA SONIC] Error: No valid user-led messages after normalization")
            return None

        # Merge consecutive same-role messages instead of skipping them
        merged = []
        for item in normalized:
            if merged and merged[-1]["role"] == item["role"]:
                merged[-1]["text"] += " " + item["text"]
            else:
                merged.append(item)

        # Final message should be user so model can generate assistant reply
        if merged[-1]["role"] != "user":
            print("[NOVA SONIC] Last message was assistant; appending lightweight user reprompt")
            merged.append({
                "role": "user",
                "text": "Please continue the conversation naturally."
            })

        messages = [_msg(item["role"], item["text"]) for item in merged]

        print(f"[NOVA SONIC] Sending {len(messages)} messages to Bedrock")

        body = {
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": 80,
                "temperature": 0.5,
                "topP": 0.9
            }
        }

        if system_prompt:
            body["system"] = [{"text": system_prompt}]

        response = bedrock_client.invoke_model(
            modelId=model_id,
            body=json.dumps(body)
        )

        response_body = json.loads(response["body"].read().decode("utf-8"))

        if "output" in response_body:
            result = response_body["output"]["message"]["content"][0]["text"]
        elif "content" in response_body:
            result = response_body["content"][0]["text"]
        else:
            print(f"Unexpected response format in conversation: {response_body}")
            return None

        print(f"[NOVA SONIC] Generated response: {result[:100]}...")
        return result

    except ClientError as e:
        _last_nova_sonic_error_code = e.response.get("Error", {}).get("Code")
        print(f"[NOVA SONIC] ClientError: {e}")
        return None
    except Exception as e:
        print(f"[NOVA SONIC] Exception: {e}")
        import traceback
        traceback.print_exc()
        return None


def synthesize_speech_polly(text, voice_id=None, output_format=None, engine=None):
    """
    Generate speech audio bytes using AWS Polly.

    Args:
        text: Plain text to synthesize
        voice_id: Polly voice ID (env TTS_VOICE or default)
        output_format: Audio format (mp3|pcm|ogg_vorbis)
        engine: Polly engine (standard|neural)

    Returns:
        Audio bytes or None on failure
    """
    if not text or not text.strip():
        return None

    voice_id = voice_id or os.getenv('TTS_VOICE', 'Joanna')
    output_format = output_format or os.getenv('TTS_OUTPUT_FORMAT', 'mp3')
    engine = engine or os.getenv('TTS_ENGINE', 'neural')

    try:
        response = polly_client.synthesize_speech(
            Text=text,
            VoiceId=voice_id,
            OutputFormat=output_format,
            Engine=engine
        )

        audio_stream = response.get('AudioStream')
        if not audio_stream:
            return None

        return audio_stream.read()

    except ClientError as e:
        print(f"Polly Error: {e}")
        return None
    except Exception as e:
        print(f"Polly Error: {e}")
        import traceback
        traceback.print_exc()
        return None

def call_nova_vision(image_bytes: bytes, prompt: str, system_prompt: str | None = None):
    """
    Call a Nova vision-capable model with an image + text prompt.
    Returns the model's text response (string) or None.
    """
    try:
        import base64
        
        # Use a vision-capable model:
        model_id = os.getenv("NOVA_VISION_MODEL_ID", "amazon.nova-lite-v1:0")
        # (You can change to "amazon.nova-pro-v1:0" if you have access)

        # Base64 encode the image for invoke_model
        image_base64 = base64.b64encode(image_bytes).decode('utf-8')
        
        content = [
            {
                "image": {
                    "format": "jpeg",  # you're uploading JPG from Unity
                    "source": {"bytes": image_base64}
                }
            },
            {"text": prompt}
        ]

        messages = [{"role": "user", "content": content}]
        
        # Build the request body for invoke_model
        body = {
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": 500,
                "temperature": 0.2,
                "topP": 0.9
            }
        }
        
        # Add system prompt if provided
        if system_prompt:
            body["system"] = [{"text": system_prompt}]

        # Call invoke_model with JSON payload
        response = bedrock_client.invoke_model(
            modelId=model_id,
            body=json.dumps(body)
        )
        
        # Parse response
        response_body = json.loads(response['body'].read().decode('utf-8'))
        
        # Handle different response formats
        if "output" in response_body:
            return response_body["output"]["message"]["content"][0]["text"]
        elif "content" in response_body:
            return response_body["content"][0]["text"]
        else:
            print(f"Unexpected response format: {response_body}")
            return None

    except ClientError as e:
        print(f"Nova Vision Error: {e}")
        return None
    except Exception as e:
        print(f"Nova Vision Error: {e}")
        return None


def call_nova_act(prompt, system_prompt=None, tools=None):
    try:
        model_id = "amazon.nova-act-v1:0"

        messages = []
        if system_prompt:
            messages.append(_msg("user", system_prompt))
        messages.append(_msg("user", prompt))

        # Build the request body for invoke_model
        body = {
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": 1024,
                "temperature": 0.2,
                "topP": 0.9
            }
        }

        if tools:
            body["toolConfig"] = {"tools": tools}

        # Call invoke_model with JSON payload
        response = bedrock_client.invoke_model(
            modelId=model_id,
            body=json.dumps(body)
        )
        
        # Parse response
        response_body = json.loads(response['body'].read().decode('utf-8'))
        return response_body["output"]["message"]

    except ClientError as e:
        print(f"Nova Act Error: {e}")
        return None
    except Exception as e:
        print(f"Nova Act Error: {e}")
        return None


import time
import requests

def upload_audio_to_s3(audio_bytes: bytes, s3_key: str) -> str | None:
    """
    Upload WAV audio to S3 and return an S3 URI (s3://bucket/key)
    """
    try:
        bucket_name = os.getenv("S3_BUCKET_NAME")
        if not bucket_name:
            print("S3_BUCKET_NAME is not set in .env")
            return None

        s3_client.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=audio_bytes,
            ContentType="audio/wav"
        )

        return f"s3://{bucket_name}/{s3_key}"
    except Exception as e:
        print(f"Audio S3 Upload Error: {e}")
        return None


def start_transcription_job(job_name: str, media_s3_uri: str, language_code: str = "en-US") -> bool:
    """
    Start an AWS Transcribe job using audio stored in S3
    """
    try:
        transcribe_client.start_transcription_job(
            TranscriptionJobName=job_name,
            LanguageCode=language_code,
            MediaFormat="wav",
            Media={"MediaFileUri": media_s3_uri},
        )
        return True
    except Exception as e:
        print(f"Start Transcribe Error: {e}")
        return False


def wait_and_get_transcript_text(job_name: str, timeout_seconds: int = 60) -> str | None:
    """
    Poll AWS Transcribe until complete, then download transcript text
    """
    start_time = time.time()

    while True:
        try:
            resp = transcribe_client.get_transcription_job(TranscriptionJobName=job_name)
            job = resp["TranscriptionJob"]
            status = job["TranscriptionJobStatus"]

            if status == "COMPLETED":
                transcript_url = job["Transcript"]["TranscriptFileUri"]
                r = requests.get(transcript_url, timeout=10)
                r.raise_for_status()
                data = r.json()

                # Extract transcript string
                return data["results"]["transcripts"][0]["transcript"]

            if status == "FAILED":
                print("Transcribe job failed:", job.get("FailureReason"))
                return None

            if time.time() - start_time > timeout_seconds:
                print("Transcribe timeout")
                return None

            time.sleep(1.0)

        except Exception as e:
            print(f"Transcribe Poll Error: {e}")
            return None


def transcribe_audio_bedrock(audio_bytes):
    """
    Transcribe audio using Bedrock
    (Falls back to Nova if actual transcription service not available)
    
    Args:
        audio_bytes: Audio data in WAV format
    
    Returns:
        Transcribed text
    """
    # Note: Bedrock doesn't have native speech-to-text
    # In production, use AWS Transcribe service
    # For now, return placeholder
    return "User: I'd like a table for 2 at 8pm"


