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

@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot with ElevenLabs TTS is running"}

# Add this after your app initialization
AUDIO_DIR = Path(__file__).parent.absolute() / "audio"
AUDIO_DIR.mkdir(exist_ok=True)

print(f"Audio directory: {AUDIO_DIR}")
print(f"Files in directory: {os.listdir(AUDIO_DIR)}")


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

def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))

def record_until_silence(filename="input.wav", samplerate=SAMPLE_RATE, silence_threshold=SILENCE_THRESHOLD,
                        silence_duration=SILENCE_DURATION):
    """Record audio until silence is detected."""
    print("🎤 Speak (auto-stop when silent)...")
    chunk_duration = 0.1  # seconds
    chunk_samples = int(samplerate * chunk_duration)
    silence_chunks = int(silence_duration / chunk_duration)
    buffer = []
    silence_count = 0

    with sd.InputStream(samplerate=samplerate, channels=1, dtype='int16') as stream:
        while True:
            chunk, _ = stream.read(chunk_samples)
            buffer.append(chunk)
            amplitude = np.abs(chunk).mean()

            if amplitude < silence_threshold:
                silence_count += 1
            else:
                silence_count = 0

            if silence_count > silence_chunks:
                break

    audio = np.concatenate(buffer, axis=0)
    write(filename, samplerate, audio)
    print("✅ Recording finished (silence detected).")

async def transcribe_audio(filename="input.wav"):
    """Transcribe audio using ElevenLabs speech-to-text."""
    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}

    try:
        with open(filename, "rb") as f:
            files = {"file": f}
            data = {"model_id": "scribe_v1"}
            response = requests.post(url, headers=headers, files=files, data=data)

            if response.status_code == 200:
                text = response.json().get("text", "").strip()
                if text:
                    print(f"🗣️ You said: {text}")
                    return text
                return None
            else:
                print(f"❌ Transcription failed: {response.text}")
                return None
    except Exception as e:
        print(f"❌ Error during transcription: {str(e)}")
        return None

def text_to_speech(text, voice_id=VOICE_ID):
    """Convert text to speech using ElevenLabs."""
    if not text or not text.strip():
        return None

    print(f"🤖 AI: {text}")
    try:
        audio = elevenlabs.text_to_speech.convert(
            text=text,
            voice_id=voice_id,
            model_id="eleven_multilingual_v2",
            output_format="mp3_44100_128",
        )
        return audio
    except Exception as e:
        print(f"❌ Error in text-to-speech: {str(e)}")
        return None

async def stream_tts_to_file(text: str, voice_id: str, model_id: str = "eleven_flash_v2_5") -> str:
    """
    Streams ElevenLabs TTS audio and writes to twilio_voice/audio/<uuid>.mp3.
    Ensures file is fully written before returning.
    """
    uri = f"wss://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream-input?model_id={model_id}"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}

    audio_dir = os.path.join(os.path.dirname(__file__), "audio")
    os.makedirs(audio_dir, exist_ok=True)
    filename = f"tts_{uuid.uuid4().hex}.mp3"
    file_path = os.path.join(audio_dir, filename)

    try:
        async with websockets.connect(uri, extra_headers=headers) as eleven_ws:
            await eleven_ws.send(json.dumps({"text": text}))

            # Write audio chunks directly to file (streamed)
            with open(file_path, "wb") as f:
                while True:
                    msg = await eleven_ws.recv()
                    data = json.loads(msg)

                    audio_b64 = data.get("audio")
                    if audio_b64:
                        audio_bytes = base64.b64decode(audio_b64)
                        f.write(audio_bytes)

                    if data.get("isFinal"):
                        break

                f.flush()
                os.fsync(f.fileno())  # ✅ force flush to disk before return

        print(f"✅ ElevenLabs TTS saved completely: {file_path}")
        return file_path

    except Exception as e:
        print(f"❌ Error streaming ElevenLabs TTS: {e}")
        return None

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    voice_response = VoiceResponse()

    form_data = await request.form()
    call_sid = form_data.get('CallSid', 'default')
    business_phone = form_data.get('Called')
    customer_phone = form_data.get('Caller')

    # Start audio stream to your FastAPI /stream endpoint
    start = Start()
    stream = Stream(url=f"wss://{TWILIO_URL}/stream")

    # ✅ Proper Twilio way to include parameters
    stream.parameter(name="business_phone", value=business_phone)
    stream.parameter(name="customer_phone", value=customer_phone)
    stream.parameter(name="call_sid", value=call_sid)

    start.append(stream)
    voice_response.append(start)

    # ✅ Play your static greeting file instead of TTS

    # greeting_url = f"https://{TWILIO_URL}/audio/greeting.mp3"
    # print(f"🎧 Playing greeting from: {greeting_url}")
    # voice_response.play(greeting_url)

    # ✅ Keep Twilio connected for 10 minutes while streaming continues
    voice_response.pause(length=600)

    return str(voice_response)


@app.post("/call-events", response_class=PlainTextResponse)
async def call_events(request: Request):
    """Handle Twilio call status events like 'completed' (hangup)."""
    try:
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        call_status = form_data.get("CallStatus")
        duration = form_data.get("CallDuration", "0")
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')

        logger.info(f"Call {call_sid} status: {call_status} (duration: {duration}s)")

        if call_status == "completed":
            # Sync conversation to database
            conversation = ConversationManager(call_sid, business_phone, customer_phone)
            now = datetime.now(timezone.utc)
            conversation.sync_redis_with_db(now.strftime('%a, %d %b %Y %H:%M:%S %z'))
            logger.info(f"Call {call_sid} completed. Data synced to database.")

        return "OK"
    except Exception as e:
        logger.error(f"Error in call_events: {str(e)}")
        return "ERROR"

def transcribe_elevenlabs(wav_io):
    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}
    files = {"file": ("audio.wav", wav_io, "audio/wav")}
    data = {"model_id": "scribe_v1"}
    r = requests.post(url, headers=headers, files=files, data=data)
    if r.status_code == 200:
        return r.json().get("text", "")
    print("❌ STT failed:", r.text)
    return ""


def text_to_speech_file(text: str, call_sid: str = None) -> str:
    """
    Generate ElevenLabs TTS from text and save to the audio directory.
    If call_sid is provided, instructs Twilio to play the audio.

    Args:
        text (str): The text to convert to speech.
        call_sid (str, optional): Twilio CallSid for playing the audio.

    Returns:
        str: Path to the saved MP3 file.
    """
    if not text or not text.strip():
        raise ValueError("❌ Cannot synthesize empty text.")

    try:
        # Generate speech using ElevenLabs
        audio_stream = elevenlabs.text_to_speech.convert(
            text=text,
            voice_id=VOICE_ID,
            model_id=MODEL_ID,
            output_format="mp3_44100_128",
        )

        # Ensure audio directory exists
        AUDIO_DIR.mkdir(exist_ok=True, parents=True)

        # Save to audio directory with a random filename
        filename = f"tts_{uuid.uuid4().hex}.mp3"
        file_path = AUDIO_DIR / filename

        with open(file_path, "wb") as f:
            f.write(audio_stream.read())

        print(f"✅ ElevenLabs TTS saved: {file_path}")

        # If Twilio call SID is provided, instruct Twilio to play this file
        if call_sid:
            try:
                audio_url = f"https://{TWILIO_URL}/audio/{filename}"
                twilio_client.calls(call_sid).update(url=audio_url, method="POST")
                print(f"📞 Twilio instructed to play: {audio_url}")
            except Exception as e:
                print(f"❌ Failed to play audio on Twilio call {call_sid}: {e}")

        return str(file_path)

    except Exception as e:
        print(f"❌ ElevenLabs TTS generation failed: {e}")
        return None

async def stream_tts_chunks_to_twilio(call_sid, voice_id: str, text: str, model_id: str = "eleven_flash_v2_5"):
    # 1️⃣ Generate and save the audio file synchronously within async loop
    audio_path = await stream_tts_to_file(text, voice_id, model_id)
    if not audio_path or not os.path.exists(audio_path):
        print("❌ Audio file was not created successfully.")
        return

    # 2️⃣ Build URL that Twilio can access
    filename = os.path.basename(audio_path)
    audio_url = f"https://{TWILIO_URL}/audio/{filename}"

    # 3️⃣ Update the live Twilio call to play the audio
    try:
        twilio_client.calls(call_sid).update(url=audio_url, method="POST")
        print(f"📞 Twilio is now playing: {audio_url}")
    except Exception as e:
        print(f"❌ Failed to trigger Twilio playback: {e}")


@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    await websocket.accept()
    print("🎧 Twilio stream connected")
    frames = bytearray()
    conversation = None
    call_sid = business_phone = customer_phone = None
    voice_id = VOICE_ID

    try:
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)
            event = data.get("event")

            if event == "start":
                params = data["start"].get("customParameters", {})
                call_sid = params.get("call_sid")
                business_phone = params.get("business_phone")
                customer_phone = params.get("customer_phone")
                conversation = ConversationManager(call_sid, business_phone, customer_phone)
                print(f"📞 Call {call_sid} – streaming started")
                # Optionally send an initial greeting via TTS stream
                greeting = await conversation.get_ai_response()
                print(greeting)
                asyncio.create_task(stream_tts_chunks_to_twilio(call_sid, websocket, voice_id, greeting["content"]))
                continue

            elif event == "media":
                payload = base64.b64decode(data["media"]["payload"])
                frames.extend(payload)
                # Optional: if frames reach some length or silence detected → do partial STT
                if len(frames) > 8000:
                    # convert part of frames to WAV and transcribe
                    wav_io = io.BytesIO()
                    with wave.open(wav_io, "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(1)
                        wf.setframerate(8000)
                        wf.writeframes(frames)
                    wav_io.seek(0)
                    user_text = transcribe_elevenlabs(wav_io)
                    if user_text:
                        print(f"🗣️ Partial user text: {user_text}")
                        ai_reply = await conversation.handle_user_input(user_text)
                        # interrupt current playback and stream reply
                        await stream_tts_chunks_to_twilio(call_sid, websocket, voice_id, ai_reply)
                        frames.clear()
                        continue

            elif event == "stop":
                print("🛑 Stream ended")
                # Final transcribe
                wav_io = io.BytesIO()
                with wave.open(wav_io, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(1)
                    wf.setframerate(8000)
                    wf.writeframes(frames)
                wav_io.seek(0)
                text = transcribe_elevenlabs(wav_io)
                print(f"🗣️ Final user text: {text}")
                ai_reply = await conversation.handle_user_input(text)
                await stream_tts_chunks_to_twilio(call_sid, websocket, voice_id, ai_reply)
                break

    except WebSocketDisconnect:
        print("❌ Twilio WebSocket disconnected")

def detect_voice_activity(payload: bytes, threshold: int = 100):
    """Simple voice detection based on μ-law amplitude."""
    arr = np.frombuffer(payload, dtype=np.uint8)
    mean_amp = np.abs(arr - 128).mean()
    return mean_amp > threshold

async def stop_playback_to_twilio(call_sid):
    try:
        twilio_client.calls(call_sid).update(url=f"https://{TWILIO_URL}/halt", method="POST")
        print(f"⛔ Playback interrupted for {call_sid}")
    except Exception as e:
        print(f"❌ Failed to stop playback: {e}")

async def stream_tts_to_twilio(twilio_ws: WebSocket, text: str):
    """Stream ElevenLabs realtime TTS back to Twilio."""
    uri = f"wss://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/stream-input?model_id={MODEL_ID}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
    }

    async with websockets.connect(uri, extra_headers=headers) as eleven_ws:
        print("🔊 Connected to ElevenLabs Realtime TTS")

        # Send the text for synthesis
        await eleven_ws.send(json.dumps({"text": text}))

        while True:
            msg = await eleven_ws.recv()
            data = json.loads(msg)

            if data.get("audio"):
                # Send each audio chunk directly to Twilio
                await twilio_ws.send_text(json.dumps({
                    "event": "media",
                    "media": {"payload": data["audio"]}  # base64 audio chunk
                }))

            if data.get("isFinal"):
                print("✅ Finished streaming TTS")
                break

if __name__ == "__main__":
    directory=os.path.join(os.path.dirname(__file__), "audio")
    print(directory)
    import uvicorn
    uvicorn.run("main_bidirectional:app", host="0.0.0.0", port=8000, reload=True)
