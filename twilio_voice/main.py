# ---------------------------------------------------------
# PATCH FIRST — Required for WS to work Hany
# ---------------------------------------------------------
from gevent import monkey
monkey.patch_all()
from pathlib import Path
from flask import Flask, request, Response
from gevent import pywsgi
from geventwebsocket.handler import WebSocketHandler
from geventwebsocket import WebSocketApplication, Resource
import logging
import json
from twilio.twiml.voice_response import VoiceResponse
import os
import base64
import audioop
import wave
from datetime import datetime
from dotenv import load_dotenv
from io import BytesIO
from elevenlabs.client import ElevenLabs
import redis
from openai import OpenAI
import httpx

AUDIO_DIR = "recordings"
os.makedirs(AUDIO_DIR, exist_ok=True)

# Try multiple possible locations
possible_paths = [
    Path(__file__).parent.parent / '.env',  # Parent dir
    Path(__file__).parent / '.env',         # Current dir
    Path('.env'),                           # Working dir
    Path('..') / '.env',                    # Parent of working dir
]

for env_path in possible_paths:
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)
        print(f"Loaded .env from: {env_path}")
        break
    else:
        print("No .env file found in any common locations")


redis_pool = redis.ConnectionPool(
    host=os.getenv("REDIS_HOST"),          # or "localhost" if running locally
    port=os.getenv("REDIS_PORT"),
    db=os.getenv("REDIS_DB"),
    decode_responses=True
)
redis_client = redis.Redis(connection_pool=redis_pool)

# Initialize OpenAI client with custom HTTP client for better timeout handling
openai_client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY"),
    http_client=httpx.Client(
        timeout=httpx.Timeout(int(os.getenv('OPENAI_TIMEOUT_SECONDS', 30)), connect=10.0),
        limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
    )
)
from conversation_manager.conversation_manager import ConversationManager
conversation = None
# Flask app for HTTP routes
app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("MediaWS")

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
log.info(f"env_path:{env_path}")
log.info(f"ELEVENLABS_API_KEY: {ELEVENLABS_API_KEY}")
eleven_client = ElevenLabs(api_key=ELEVENLABS_API_KEY)
voice_response = None

from ai_tools import ai_tools
# ---------------------------------------------------------
# TwiML ENDPOINT (HTTP ONLY)
# ---------------------------------------------------------
@app.route('/twiml', methods=['POST'])
def twiml():
    global conversation
    global voice_response
    print("TwiML endpoint hit!")
    call_sid = request.form.get("CallSid")
    customer_phone = request.form.get("From")
    business_phone = request.form.get("To")

    print(f"CallSid = {call_sid}")
    print(f"Caller  = {customer_phone}")
    print(f"Called  = {business_phone}")

    conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                       customer_phone=customer_phone)

    voice_response = VoiceResponse()

    voice_response.say(ai_tools.first_message())

    voice_response.start().stream(
        url="wss://twilio-websocket.polydial.com/stream"
    )

    voice_response.pause(length=3600)

    print("===== TwiML Sent =====")
    print(str(voice_response))
    print("=======================")

    return Response(str(voice_response), mimetype="text/xml")


# ---------------------------------------------------------
# WebSocket HANDLER (NO FLASK ROUTE)
# ---------------------------------------------------------
class TwilioMediaStream(WebSocketApplication):
    SILENCE_THRESHOLD = 200         # RMS threshold
    SILENCE_FRAMES = 80             # 8 frames ≈ 1 second of silence
    def on_open(self):
        self.audio_buffer = bytearray()
        self.silence_counter = 0
        self.segment_index = 1
        self.call_sid = None
        self.from_number = None
        self.to_number = None
        log.info("WebSocket connected from Twilio")

    def on_message(self, message):
        if message is None:
            return

        try:
            data = json.loads(message)
        except Exception:
            log.warning("Non-JSON frame received — skipping")
            return

        event = data.get("event")

        if  event == "start":
            log.info("Media stream started")
            start = data.get("start", {})
            self.call_sid = start.get("callSid")

            log.info(f"Start Event:")
            log.info(f"  CallSid = {self.call_sid}")

        elif event == "media":
            # Extract base64 payload
            payload = data["media"]["payload"]
            mulaw_audio = base64.b64decode(payload)
            # Convert μ-law → PCM16
            pcm = audioop.ulaw2lin(mulaw_audio, 2)
            # RMS (volume level)
            rms = audioop.rms(pcm, 2)
            # Silence detection
            if rms < self.SILENCE_THRESHOLD:
                self.silence_counter += 1
            else:
                self.silence_counter = 0
                # Append to buffer
                self.audio_buffer.extend(pcm)

            # If silence period reached → split file
            if self.silence_counter >= self.SILENCE_FRAMES:
                if len(self.audio_buffer) > 0:
                    log.info(f"Transcribe Segment :")
                    log.info(f"  CallSid = {self.call_sid}")
                    #self.save_wav()
                    user_input = self.transcribe_segment()
                    log.info(f"📝 Segment {self.segment_index} : {user_input}")
                    ai_response = conversation.handle_user_input(user_input)
                    log.info(f"📝 AI Response : {ai_response}")
                    self.audio_buffer = bytearray()
                    self.segment_index += 1
                self.silence_counter = 0

        elif event == "stop":
            log.info("Twilio ended stream — saving WAV")
            log.info(f"Stop Event:")
            log.info(f"  CallSid = {self.call_sid}")
            #self.save_wav()
            self.ws.close()

    def transcribe_segment(self):
        """
        Handle a completed audio segment:
        - Optionally skip super-short segments
        - Send to ElevenLabs STT
        - Optionally save WAV for debugging
        """
        # Skip very short segments (<0.5 sec)
        if len(self.audio_buffer) < 8000:  # 8000 bytes ≈ 0.5 sec at 8kHz mono 16-bit
            log.info("Skipping very short segment")
            return

        # 1) Build in-memory WAV for STT
        wav_buffer = BytesIO()
        with wave.open(wav_buffer, "wb") as wf:
            wf.setnchannels(1)      # mono
            wf.setsampwidth(2)      # 16-bit
            wf.setframerate(8000)   # Twilio sample rate
            wf.writeframes(self.audio_buffer)

        wav_buffer.seek(0)
        # 2) Only save to disk if we have a valid buffer
        if wav_buffer is not None:
            self.save_wav(wav_buffer)

        try:
            transcription = eleven_client.speech_to_text.convert(
                file=wav_buffer,
                model_id="scribe_v1",       # or scribe_v2 / whichever you prefer
                language_code="eng",        # or None for auto-detect
                diarize=False,              # you can enable if you want
                tag_audio_events=False,
            )
            # The SDK returns a structured object; logging is easiest:
            log.info(f"📝 Segment {self.segment_index} text: {transcription.text}")
            return transcription.text
        except Exception as e:
            log.error(f"Error calling ElevenLabs STT: {e}")

    def save_wav(self, wav_buffer):
        """Save buffered audio as a proper WAV file."""
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"call_{timestamp}_{self.segment_index}.wav"
        file_path = os.path.join(AUDIO_DIR, filename)

        # Write the buffer content to file
        with open(file_path, "wb") as f:
            f.write(wav_buffer.getvalue())

        # Reset buffer for STT use
        wav_buffer.seek(0)

        log.info(f"Saved WAV file: {file_path}")


# ---------------------------------------------------------
# COMBINE FLASK + WEBSOCKET ROUTES
# ---------------------------------------------------------
ws_app = Resource({
    '/twiml': app,                 # HTTP → Flask
    '/stream': TwilioMediaStream   # WS → WebSocket handler
})


# ---------------------------------------------------------
# SERVER
# ---------------------------------------------------------
def run():
    server = pywsgi.WSGIServer(
        ('0.0.0.0', 8000),
        ws_app,
        handler_class=WebSocketHandler
    )
    log.info("Server running on port 8000")
    server.serve_forever()

if __name__ == '__main__':
    run()
