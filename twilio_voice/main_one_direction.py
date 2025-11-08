import os
import logging
import json
import asyncio
import random
import string
import numpy as np
import sounddevice as sd
from datetime import datetime, timezone
from fastapi import FastAPI, Request, Response, Form
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
from twilio.rest import Client
from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs
from elevenlabs.play import play
from scipy.io.wavfile import write
from conversation_manager.conversation_manager import ConversationManager
import requests
import base64
import wave
import io
import tempfile
import uuid
import websockets  # 👈 required for ElevenLabs streaming
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
import httpx
import time

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# Initialize Twilio client
twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'),
    os.getenv('TWILIO_AUTH_TOKEN')
)

# Initialize ElevenLabs client
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
elevenlabs = ElevenLabs(api_key=ELEVENLABS_API_KEY)
VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # Default voice ID
MODEL_ID = "eleven_multilingual_v2"
# Audio settings
SAMPLE_RATE = 44100
SILENCE_THRESHOLD = 500
SILENCE_DURATION = 1.0

TWILIO_URL = os.getenv('TWILIO_URL')

# Add this after your app initialization
AUDIO_DIR = Path(__file__).parent.absolute() / "audio"
AUDIO_DIR.mkdir(exist_ok=True)

print(f"Audio directory: {AUDIO_DIR}")
print(f"Files in directory: {os.listdir(AUDIO_DIR)}")

SILENCE_THRESHOLD = 500       # amplitude threshold
SILENCE_SECONDS = 2.0         # seconds of silence
FRAME_DURATION = 0.02         # 20 ms per Twilio frame
SILENCE_FRAMES = int(SILENCE_SECONDS / FRAME_DURATION)
pass
@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot with ElevenLabs TTS is running"}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    # Security check
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    file_path = AUDIO_DIR / filename

    # Debug output
    print(f"Looking for file at: {file_path}")
    print(f"File exists: {file_path.exists()}")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path=file_path,
        media_type="audio/mpeg",
        filename=filename
    )

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Twilio hits this first when a call starts."""
    form_data = await request.form()
    call_sid = form_data.get('CallSid')
    business_phone = form_data.get('Called')
    customer_phone = form_data.get('Caller')

    voice_response = VoiceResponse()

    # Start Twilio → FastAPI WebSocket stream
    start = Start()
    stream = Stream(url=f"wss://{TWILIO_URL}/stream")
    stream.parameter(name="business_phone", value=business_phone)
    stream.parameter(name="customer_phone", value=customer_phone)
    stream.parameter(name="call_sid", value=call_sid)
    start.append(stream)
    voice_response.append(start)

    # Play your greeting file (ensure greeting.mp3 exists under /audio)
    greeting_url = f"https://{TWILIO_URL}/audio/greeting.mp3"
    voice_response.play(greeting_url)
    print(f"📞 Call started: {call_sid}")
    # Keep call open for up to 10 min
    voice_response.pause(length=600)


    return str(voice_response)

# ---------- MAIN TWILIO STREAM ----------
@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    await websocket.accept()
    print("🎧 Twilio stream connected")

    frames = bytearray()
    conversation = None
    call_sid = None
    business_phone = None
    customer_phone = None
    silence_counter = 0
    try:
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)
            event = data.get("event")

            if event == "start":
                start_data = data["start"]
                params = start_data.get("customParameters", {})
                business_phone = params.get("business_phone")
                customer_phone = params.get("customer_phone")
                call_sid = params.get("call_sid")
                print(f"📞 Call started: {call_sid}")
                conversation = ConversationManager(call_sid, business_phone, customer_phone)
                # greeting = await conversation.get_ai_response()
                # print(greeting)
                # audio_url = await elevenlabs_tts_to_file(greeting['content'])
                # twilio_client.calls(call_sid).update(url=audio_url, method="GET")
                #print(f"📞 Twilio now playing: {audio_url}")
                continue

            elif event == "media":
                # decode μ-law audio
                payload = base64.b64decode(data["media"]["payload"])
                frames.extend(payload)

                # compute simple energy
                amplitude = np.abs(np.frombuffer(payload, dtype=np.int8)).mean()
                if amplitude < SILENCE_THRESHOLD:
                    silence_counter += 1
                else:
                    silence_counter = 0
                    last_activity = time.time()

                # 2 seconds of silence detected
                if silence_counter > SILENCE_FRAMES and len(frames) > 0:
                    print("🛑 Silence detected — processing utterance…")
                    await process_utterance(frames, conversation, call_sid)
                    frames.clear()
                    silence_counter = 0

            elif event == "stop":
                print("🛑 Caller finished speaking.")
                wav_bytes = io.BytesIO()
                with wave.open(wav_bytes, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(1)
                    wf.setframerate(8000)
                    wf.writeframes(frames)
                wav_bytes.seek(0)

                user_text = transcribe_elevenlabs(wav_bytes)
                ai_reply = await conversation.handle_user_input(user_text)
                print(f"🤖 AI replied: {ai_reply}")

                # Generate ElevenLabs MP3
                audio_path = await elevenlabs_tts_to_file(ai_reply)
                filename = os.path.basename(audio_path)
                audio_url = f"https://{TWILIO_URL}/audio/{filename}"

                # Tell Twilio to play it
                try:
                    twilio_client.calls(call_sid).update(url=audio_url, method="POST")
                    print(f"📞 Playing back: {audio_url}")
                except Exception as e:
                    print(f"❌ Twilio playback failed: {e}")

                frames.clear()

    except WebSocketDisconnect:
        print("❌ Twilio disconnected")

async def process_utterance(frames: bytearray, conversation, call_sid: str):
    """Save buffered speech → transcribe → get AI reply → TTS → play"""
    # save current utterance to WAV (μ-law 8 kHz mono)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    path = f"audio/utterance_{timestamp}.wav"
    os.makedirs("audio", exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)
        wf.setframerate(8000)
        wf.writeframes(frames)
    print(f"💾 Utterance saved: {path}")

    # transcribe with ElevenLabs
    with open(path, "rb") as f:
        headers = {"xi-api-key": ELEVENLABS_API_KEY}
        files = {"file": f}
        data = {"model_id": "scribe_v1"}
        r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                          headers=headers, files=files, data=data)
        if r.status_code != 200:
            print("❌ STT failed:", r.text)
            return
        text = r.json().get("text", "").strip()
    if not text:
        print("🤫 No speech detected.")
        return
    print(f"🗣️ You said: {text}")

    # get AI reply
    ai_response = await conversation.handle_user_input(text)
    print(f"🤖 AI: {ai_response}")

    # synthesize reply via ElevenLabs
    audio_url = await elevenlabs_tts_to_file(ai_response)
    print(f"🔊 Reply saved: {audio_url}")

    # play back on call
    twilio_client.calls(call_sid).update(url=audio_url, method="GET")

# ---------- SIMPLE HELPERS ----------
def transcribe_elevenlabs(wav_io):
    """Send audio to ElevenLabs STT and return transcribed text."""
    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}
    files = {"file": ("audio.wav", wav_io, "audio/wav")}
    data = {"model_id": "scribe_v1"}
    r = requests.post(url, headers=headers, files=files, data=data)
    if r.status_code == 200:
        text = r.json().get("text", "")
        print(f"🗣️ You said: {text}")
        return text
    print("❌ STT failed:", r.text)
    return ""

async def elevenlabs_tts_to_file(text: str) -> str:
    """Generate TTS using ElevenLabs HTTPS endpoint and save to twilio_voice/audio/tts_<uuid>.mp3"""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Accept": "audio/mpeg",
        "Content-Type": "application/json"
    }
    payload = {
        "text": text,
        "model_id": MODEL_ID,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.8
        }
    }

    audio_dir = os.path.join(os.path.dirname(__file__), "audio")
    os.makedirs(audio_dir, exist_ok=True)
    filename = f"tts_{uuid.uuid4().hex}.mp3"
    file_path = os.path.join(audio_dir, filename)
    file_uri = f"https://{TWILIO_URL}/audio/{filename}"
    async with httpx.AsyncClient() as client:
        async with client.stream("POST", url, headers=headers, json=payload) as response:
            if response.status_code == 200:
                with open(file_path, "wb") as f:
                    async for chunk in response.aiter_bytes():
                        f.write(chunk)
                print(f"✅ TTS saved via HTTPS: {file_path}")
                return file_uri
            else:
                print(f"❌ ElevenLabs error: {response.status_code} {await response.aread()}")
                return None


# ---------- RUN ----------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main_one_direction:app", host="0.0.0.0", port=8000)
