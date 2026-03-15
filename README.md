# Pragna

Pragna is an agent that sees, listens, reasons, and acts.

This repo contains:
- `Amazon-nova-main/` (Unity Quest app)
- `backend/` (Flask API + AWS/Twilio integrations)

## Project Structure

```
Pragna/
├─ Amazon-nova-main/   # Unity Quest client
├─ backend/            # Flask API + services
└─ setup/              # Setup docs and env template
```

## System Architecture 

```
User (Meta Quest)
  -> Unity app (capture + voice + UI)
  -> Flask backend (/api)
      -> AWS S3 (image/audio storage)
      -> AWS Bedrock (Nova Micro + Nova Vision)
      -> AWS Transcribe (speech-to-text)
      -> AWS Polly (text-to-speech)
      -> Nova Act SDK (web booking automation)
      -> Twilio (phone fallback)
      -> SMTP (confirmation email)
```

Primary flow: capture image -> extract restaurant -> collect voice booking details -> execute web booking -> fallback to phone call if needed -> send confirmation.

## Quick Start

1. Set up backend environment variables:
   - Copy `setup/env.example` to `backend/.env`.
   - Fill values in `backend/.env`.
2. Start backend:
   - `cd backend`
   - `pip install -r requirements.txt`
   - `python run.py`
3. Open `Amazon-nova-main/` in Unity.
4. In Unity, set backend URL to `http://<YOUR_PC_IP>:5000/api` for Quest device testing.
5. Build and run on Meta Quest.

For simple step-by-step setup, see `setup/SETUP.md`.

## Supported Run Modes

- Unity Editor + local backend (`http://localhost:5000/api`)
- Quest device + backend on PC LAN (`http://<YOUR_PC_IP>:5000/api`)

## Cloudflared (Needed for Twilio Fallback)

If you want phone-call fallback, expose your local backend publicly:

1. Start backend (`python run.py`).
2. In repo root, start tunnel:
   - `./cloudflared.exe tunnel --url http://localhost:5000`
3. Copy the generated `https://...trycloudflare.com` URL.
4. Set `BACKEND_URL` in `backend/.env` to that URL (without `/api`).
5. Restart backend after updating `.env`.

Example:
- `BACKEND_URL=https://your-subdomain.trycloudflare.com`
