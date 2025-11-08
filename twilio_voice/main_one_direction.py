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
import audioop
from pydub import AudioSegment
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
    # greeting_url = f"https://{TWILIO_URL}/audio/greeting.mp3"
    # voice_response.play(greeting_url)
    print(f"📞 Call started: {call_sid}")
    # Keep call open for up to 10 min
    voice_response.pause(length=600)


    return str(voice_response)

# ---------- MAIN TWILIO STREAM ----------
@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    """Receive Twilio audio and save to a .wav file with better quality."""
    await websocket.accept()
    print("🎧 Twilio stream connected")

    frames = bytearray()

    try:
        while True:
            msg = await websocket.receive_text()
            data = json.loads(msg)
            event = data["event"]

            if event == "start":
                start_data = data["start"]
                params = start_data.get("customParameters", {})
                business_phone = params.get("business_phone")
                customer_phone = params.get("customer_phone")
                call_sid = params.get("call_sid")
                print(f"📞 Call started: {call_sid}")
                conversation = ConversationManager(call_sid, business_phone, customer_phone)

            if event == "media":
                # Decode base64-encoded μ-law audio
                payload = base64.b64decode(data["media"]["payload"])
                frames.extend(payload)

            elif event == "stop":
                print("🛑 Stream stopped — saving audio...")
                file_path= save_twilio_audio(frames)
                text = transcribe_elevenlabs(file_path)
                if text:
                    response_text = f"✅ Transcription result: {text}"
                else:
                    response_text = "⚠️ No transcription returned."
                break
                audio_url = elevenlabs_tts_to_wav(response_text)
                twilio_client.calls(call_sid).update(url=audio_url, method="GET")



    except WebSocketDisconnect:
        print("❌ Twilio disconnected before stop event")

# ✅ NEW ENDPOINT — handles call end/hangup
@app.post("/call-events", response_class=PlainTextResponse)
async def call_events(request: Request):
    """Handle Twilio call status events like 'completed' (hangup)"""
    try:
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        call_status = form_data.get("CallStatus")  # 'completed', 'busy', 'no-answer', etc.
        duration = form_data.get("CallDuration", "0")
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        direction = form_data.get('Direction')
        timestamp = form_data.get('Timestamp')

        logger.info(f"📞 Call ended - SID: {call_sid}, Status: {call_status}, Duration: {duration} sec")

        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                           customer_phone=customer_phone)
        conversation.sync_redis_with_db(timestamp, call_status, duration, direction)

        return PlainTextResponse("OK")
    except Exception as e:
        logger.error(f"❌ Error in /call-events: {str(e)}", exc_info=True)
        return PlainTextResponse("Error", status_code=500)

def save_twilio_audio(frames: bytearray, directory="audio"):
    """
    Save Twilio μ-law PCM audio to a clear 16-bit PCM WAV file.
    """
    os.makedirs(directory, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    file_path = os.path.join(directory, f"recording_{timestamp}.wav")

    # 🔁 Convert μ-law (8-bit) → linear PCM16
    pcm_frames = audioop.ulaw2lin(frames, 2)  # 2 bytes/sample = 16-bit

    # 📝 Write WAV header with proper parameters
    with wave.open(file_path, "wb") as wf:
        wf.setnchannels(1)       # mono
        wf.setsampwidth(2)       # 16-bit PCM
        wf.setframerate(8000)    # Twilio audio rate
        wf.writeframes(pcm_frames)

    print(f"✅ Saved high-quality audio: {file_path}")
    output_path = file_path.replace(".wav", "_16k.wav")
    audio = AudioSegment.from_wav(file_path)
    audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
    audio.export(output_path, format="wav")
    print(f"🔄 Resampled to 16kHz: {output_path}")

    return output_path

def transcribe_elevenlabs(file_path: str) -> str:
    """
    Send a WAV file to ElevenLabs Speech-to-Text and return the transcribed text.
    """
    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}
    data = {"model_id": "scribe_v1"}

    try:
        with open(file_path, "rb") as f:
            files = {"file": f}
            response = requests.post(url, headers=headers, data=data, files=files)

        if response.status_code == 200:
            result = response.json()
            text = result.get("text", "").strip()
            print(f"🗣️ Transcribed: {text}")


            return text
        else:
            print(f"❌ Transcription failed: {response.text}")
            return ""
    except Exception as e:
        print(f"⚠️ Error during transcription: {e}")
        return ""

def elevenlabs_tts_to_wav(text: str) -> str:
    """
    Send text to ElevenLabs TTS, save as WAV, and return the file path.
    Output folder: twilio_voice/audio/tts_<uuid>.wav
    """
    if not text or not text.strip():
        raise ValueError("Cannot synthesize empty text")

    # Folder: twilio_voice/audio (relative to this file)
    base_dir = os.path.dirname(__file__)
    audio_dir = os.path.join(base_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)

    # ElevenLabs TTS endpoint
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"

    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Accept": "audio/wav",
        "Content-Type": "application/json",
    }

    payload = {
        "text": text,
        "model_id": MODEL_ID,
        # Optional: tune as needed
        # "voice_settings": {
        #     "stability": 0.5,
        #     "similarity_boost": 0.8
        # }
    }

    # Request audio from ElevenLabs
    resp = requests.post(url, headers=headers, json=payload, stream=True)

    if resp.status_code != 200:
        raise RuntimeError(f"ElevenLabs TTS failed: {resp.status_code} {resp.text}")

    # Save as unique WAV file
    filename = f"el_tts_{uuid.uuid4().hex}.wav"
    file_path = os.path.join(audio_dir, filename)
    file_uri = f"https://{TWILIO_URL}/audio/{filename}"
    with open(file_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=4096):
            if chunk:
                f.write(chunk)

    print(f"✅ ElevenLabs TTS saved WAV: {file_path}")
    return file_uri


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
    #x = transcribe_elevenlabs("audio/recording_20251108_154159_16k.wav")
    # t = "Uh, this is, uh, a test. Uh, I want to order a koshari, uh, and, uh, salsA with basbousa and, uh, hawawshi. Uh, also, uh, I would like to have some, uh, fattoush and um ali and all type of, uh, delicious, uh, Egyptian food."
    # f = elevenlabs_tts_to_wav(t)
    # print(f)
    # audio_url = elevenlabs_tts_to_wav("This is hany elgaml and I would like to thank you for everything")
    # twilio_client.calls(call_sid).update(url=audio_url, method="GET")
    import uvicorn
    uvicorn.run("main_one_direction:app", host="0.0.0.0", port=8000)
