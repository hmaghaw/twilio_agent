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
from fastapi.responses import PlainTextResponse
from fastapi import WebSocket, WebSocketDisconnect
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
MODEL_TTS = "eleven_multilingual_v2"
# Audio settings
SAMPLE_RATE = 44100
SILENCE_THRESHOLD = 500
SILENCE_DURATION = 1.0

TWILIO_URL = os.getenv('TWILIO_URL')

@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot with ElevenLabs TTS is running"}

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

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    voice_response = VoiceResponse()

    form_data = await request.form()
    call_sid = form_data.get('CallSid', 'default')
    business_phone = form_data.get('Called')
    customer_phone = form_data.get('Caller')
    conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                       customer_phone=customer_phone)
    hints = conversation.hints
    voice = conversation.get_conversation_voice()
    ai_response = await conversation.get_ai_response()

    # Start audio stream to your FastAPI endpoint
    start = Start()
    start.stream(url=f"wss://{TWILIO_URL}/stream",
                 parameters={
                     "business_phone": business_phone,
                     "customer_phone": customer_phone,
                     "call_sid": call_sid
                 }
                 )
    voice_response.append(start)

    # Say (or play) a greeting
    voice_response.play(f"{request.url.scheme}://{request.url.hostname}/audio/greeting.mp3")
    #voice_response.say("Thank you for Callig Masrawy, How can I help you today")
    #_ = text_to_speech_file("Thank you for Callig Masrawy, How can I help you today", )
    voice_response.pause(length=600)  # keep call open up to 10 minutes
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
    Generate ElevenLabs TTS from text, save to a temporary MP3,
    and optionally play it in a live Twilio call.

    Args:
        text (str): The text to convert to speech.
        call_sid (str): Optional Twilio CallSid. If provided, Twilio will play the MP3.

    Returns:
        str: Path to the saved MP3 file.
    """
    if not text or not text.strip():
        raise ValueError("❌ Cannot synthesize empty text.")

    try:
        # 1️⃣ Generate speech using ElevenLabs
        audio_stream = elevenlabs.text_to_speech.convert(
            text=text,
            voice_id=VOICE_ID,
            model_id=MODEL_TTS,
            output_format="mp3_44100_128",
        )

        # 2️⃣ Save to temporary file
        tmp_dir = tempfile.gettempdir()
        filename = f"tts_{uuid.uuid4().hex}.mp3"
        file_path = os.path.join(tmp_dir, filename)
        with open(file_path, "wb") as f:
            f.write(audio_stream.read())

        print(f"✅ ElevenLabs TTS saved: {file_path}")

        # 3️⃣ If Twilio call SID is provided, instruct Twilio to play this file
        if call_sid:
            try:
                audio_url = f"https://{TWILIO_URL}/audio/{filename}"
                twilio_client.calls(call_sid).update(url=audio_url, method="POST")
                print(f"📞 Twilio instructed to play: {audio_url}")
            except Exception as e:
                print(f"❌ Failed to play audio on Twilio call {call_sid}: {e}")

        return file_path

    except Exception as e:
        print(f"❌ ElevenLabs TTS generation failed: {e}")
        return None

@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    await websocket.accept()
    print("🎧 Twilio stream connected")
    frames = bytearray()
    call_sid = None
    business_phone = None
    customer_phone = None
    try:
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)

            # =====================================================
            # ✅ STEP 1: Handle START event — capture metadata here
            # =====================================================
            if data["event"] == "start":
                start_data = data["start"]
                #call_sid = start_data.get("callSid")
                stream_sid = start_data.get("streamSid")

                # Extract custom parameters passed from /voice
                custom_params = start_data.get("customParameters", {})
                params = json.loads(custom_params['parameters'].replace("'", '"'))
                business_phone = params.get("business_phone")
                customer_phone = params.get("customer_phone")
                call_sid = params.get("call_sid")
                conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                                   customer_phone=customer_phone)
                ai_response = await conversation.get_ai_response()

                print(f"📞 Stream started for call {call_sid}")
                print(f"🏢 Business phone: {business_phone}")
                print(f"📱 Customer phone: {customer_phone}")
                continue  # move to next event
            elif data["event"] == "media":
                payload = base64.b64decode(data["media"]["payload"])
                frames.extend(payload)

            elif data["event"] == "stop":
                print("🛑 Stream stopped — processing audio")

                # Convert Twilio 8k μ-law audio → WAV
                wav_bytes = io.BytesIO()
                with wave.open(wav_bytes, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(1)  # 8-bit μ-law
                    wf.setframerate(8000)
                    wf.writeframes(frames)
                wav_bytes.seek(0)

                # Transcribe using ElevenLabs STT
                text = transcribe_elevenlabs(wav_bytes)
                print(f"🗣️ You said: {text}")

                # 👉 Hand off to your AI conversation logic
                conversation = ConversationManager(
                    call_sid=call_sid,
                    business_phone=business_phone,
                    customer_phone=customer_phone
                )
                ai_response = await conversation.handle_user_input(text)
                print(f"🤖 AI replied: {ai_response}")

                # Convert AI reply to speech with ElevenLabs TTS
                audio_path = text_to_speech_file(ai_response, call_sid)
                print(f"Audio Path: {audio_path}")
                break

    except WebSocketDisconnect:
        print("❌ Twilio WebSocket disconnected")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main_with_elevenlabs:app", host="0.0.0.0", port=8000)
