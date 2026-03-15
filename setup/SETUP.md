# Setup Guide

## 1) Prerequisites

- Python 3.12 (some of Amazon Nova functionlity requires and run only python 3.12)
- Unity (6000.3.8f1)
- Meta Quest device (for headset testing)
- AWS account access (Bedrock, S3, Transcribe, Polly)
- Optional: Twilio account (phone fallback)

## 2) Backend Setup

1. Open terminal:
   - `cd backend`
2. Install packages:
   - `pip install -r requirements.txt`
3. Create env file:
   - Copy `setup/env.example` to `backend/.env`
4. Fill in values in `backend/.env`.
5. Run backend:
   - `python run.py`
6. Verify backend is up:
   - `http://localhost:5000/api/session/start` (POST endpoint)

## 3) Unity Setup

1. Open `Amazon-nova-main/` in Unity.
2. Find Backend API manager in scene.
3. Set backend URL:
   - Local editor testing: `http://localhost:5000/api`
   - Quest device testing: `http://<YOUR_PC_IP>:5000/api`
4. Build and run.

## 4) Basic Test Flow

1. Start app in headset.
2. Capture restaurant image.
3. Speak booking details.
4. Confirm booking.
5. Check backend logs for status.

## 5) Cloudflared Setup (for Twilio callbacks)

Use this only if you want phone fallback via Twilio.

1. Start backend first:
   - `cd backend`
   - `python run.py`
2. Open a second terminal in repo root and run:
   - `./cloudflared.exe tunnel --url http://localhost:5000`
3. Copy the `https://...trycloudflare.com` URL shown by cloudflared.
4. Set in `backend/.env`:
   - `BACKEND_URL=https://...trycloudflare.com`
5. Restart backend.

## 6) Troubleshooting

- If Quest cannot connect: use PC LAN IP, not `localhost`.
- If AWS calls fail: check AWS credentials and region in `.env`.
- If Twilio fallback fails: confirm public callback URL and Twilio credentials.
