#!/usr/bin/env python3
"""
Test environment variable loading
"""
import os
from dotenv import load_dotenv
from pathlib import Path

# Load .env file
dotenv_path = Path(__file__).resolve().parents[0] / ".env"
print(f"Loading .env from: {dotenv_path}")
print(f".env exists: {dotenv_path.exists()}")

load_dotenv(dotenv_path=dotenv_path, override=True)

print("\n" + "="*60)
print("ENVIRONMENT VARIABLES TEST")
print("="*60)

print(f"\nBACKEND_URL: {os.getenv('BACKEND_URL', 'NOT SET')}")
print(f"TWILIO_ACCOUNT_SID: {os.getenv('TWILIO_ACCOUNT_SID', 'NOT SET')[:10]}...")
print(f"TWILIO_AUTH_TOKEN: {os.getenv('TWILIO_AUTH_TOKEN', 'NOT SET')[:10]}...")
print(f"TWILIO_PHONE_NUMBER: {os.getenv('TWILIO_PHONE_NUMBER', 'NOT SET')}")
print(f"AWS_ACCESS_KEY_ID: {os.getenv('AWS_ACCESS_KEY_ID', 'NOT SET')[:10]}...")

print("\n" + "="*60)
