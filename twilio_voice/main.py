# ---------------------------------------------------------
# PATCH FIRST — Required for WS to work Hany
# ---------------------------------------------------------
from gevent import monkey
monkey.patch_all()
import gevent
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
from pydub import AudioSegment
import time
import numpy as np, base64, audioop, json, time
from voice_engine import voice_engine
from collections import OrderedDict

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

    conversation = ConversationManager(
        openai_client=openai_client,
        redis_pool=redis_pool,
        call_sid=call_sid,
        business_phone=business_phone,
        customer_phone=customer_phone
    )

    response = VoiceResponse()

    # Optional: say a greeting *before* connecting the stream
    #response.say(ai_tools.first_message())
    TWILIO_WEBSOCKET_URL = os.getenv("TWILIO_WEBSOCKET_URL")
    # 🔁 BIDIRECTIONAL stream
    with response.connect() as connect:
        connect.stream(
            url=f"wss://{TWILIO_WEBSOCKET_URL}/stream"
            # no track param here; for <Connect><Stream> you only get inbound audio
        )

    print("===== TwiML Sent =====")
    print(str(response))
    print("=======================")

    return Response(str(response), mimetype="text/xml")



# ---------------------------------------------------------
# WebSocket HANDLER (NO FLASK ROUTE)
# ---------------------------------------------------------
class TwilioMediaStream(WebSocketApplication):
    SILENCE_THRESHOLD = 200         # volume_level threshold
    SILENCE_FRAMES = 40             # 8 frames ≈ 1 second of silence
    TALKING_FRAMES = 10             # 8 frames ≈ 1 second of silence
    INTERRUPT_THRESHOLD = 30  # 🟢 ADDED (low threshold for barge-in)
    def on_open(self):
        self.talking_buffer = bytearray()
        self.silence_buffer = bytearray()
        self.silence_counter = 0
        self.talking_counter = 0
        self.segment_index = 1
        self.call_sid = None
        self.from_number = None
        self.to_number = None
        self.stream_sid = None  # 👈 ADD THIS
        self.customer_talking = False
        # AI speaking state
        self.ai_speaking = False
        self.interrupt_requested = False
        self.tts_greenlet = None  # 🟢 ADDED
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
            self.stream_sid = start.get("streamSid")  # 👈 CAPTURE THIS

            log.info(f"Start Event:")
            log.info(f"  CallSid = {self.call_sid}")
            log.info(f"  StreamSid = {self.stream_sid}")
            self.play_tts_to_twilio(ai_tools.first_message())
            #self.play_test_tone()

        elif event == "media":
            # Extract base64 payload
            payload = data["media"]["payload"]
            mulaw_audio = base64.b64decode(payload)
            # Convert μ-law → PCM16
            audio_sample_16_bit = audioop.ulaw2lin(mulaw_audio, 2)
            # RMS (volume level)
            volume_level = audioop.rms(audio_sample_16_bit, 2)
            #log.info(f"📝 Volume {self.silence_counter}: {volume_level}")
            self.interrupt_requested = False
            self.ai_speaking = False
            # Silence detection
            if volume_level < self.SILENCE_THRESHOLD:
                self.silence_counter += 1
                self.silence_buffer.extend(audio_sample_16_bit)
            else:
                self.talking_counter += 1
                if len(self.silence_buffer) > 0:
                    self.talking_buffer.extend(self.silence_buffer)
                self.talking_buffer.extend(audio_sample_16_bit)
                self.silence_counter = 0
                self.silence_buffer = bytearray()

            if self.silence_counter >= self.SILENCE_FRAMES:
                if self.talking_counter >= self.TALKING_FRAMES:
                    self.talking_buffer.extend(self.silence_buffer)
                    user_input = self.transcribe_segment()
                    ai_response = conversation.handle_user_input(user_input)
                    log.info(f"📝 AI Response : {ai_response}")
                    self.play_tts_to_twilio(ai_response)
                self.silence_counter = 0
                self.talking_counter = 0
                self.silence_buffer = bytearray()
                self.talking_buffer = bytearray()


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
        if len(self.talking_buffer) < 8000:  # 8000 bytes ≈ 0.5 sec at 8kHz mono 16-bit
            log.info("Skipping very short segment")
            return

        # 1) Build in-memory WAV for STT
        wav_buffer = BytesIO()
        with wave.open(wav_buffer, "wb") as wf:
            wf.setnchannels(1)      # mono
            wf.setsampwidth(2)      # 16-bit
            wf.setframerate(8000)   # Twilio sample rate
            wf.writeframes(self.talking_buffer)

        wav_buffer.seek(0)
        # 2) Only save to disk if we have a valid buffer
        if wav_buffer is not None:
            self.save_wav(wav_buffer)

        try:
            transcription_text = voice_engine.transcribe(wav_buffer)
            log.info(f"📝 Segment {self.segment_index} text: {transcription_text}")
            return transcription_text
        except Exception as e:
            log.error(f"Error calling STT: {e}")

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

    def play_tts_to_twilio(self, text):
        """Generate TTS audio and stream it to Twilio in a separate greenlet."""
        log.info(f"🎤 Generating and streaming TTS to Twilio: {text}")
        log.info(f"🎤 Stream_sid: {self.stream_sid}")

        # # 🛑 1. STOP ANY PREVIOUS TTS IF IT'S STILL RUNNING
        # self.interrupt_requested = False
        # if self.tts_greenlet is not None and not self.tts_greenlet.dead:
        #     log.info("🛑 Killing previous TTS greenlet")
        #     gevent.sleep(0)  # give old greenlet a chance to exit


        # 2️⃣ Generate TTS audio (MP3)
        audio_bytes = voice_engine.generate_tts_bytes(text)

        # 3️⃣ Decode MP3 → audio_sample_16_bit
        audio = AudioSegment.from_file(BytesIO(audio_bytes), format="mp3")

        # (optional) save original full-quality WAV
        os.makedirs("twilio_voice/recordings", exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        debug_path = f"twilio_voice/recordings/tts_{ts}.wav"
        audio.export(debug_path, format="wav")
        log.info(f"💾 Saved TTS WAV for debugging: {debug_path}")

        # 4️⃣ Downsample to 8kHz mono (Twilio format)
        audio = audio.set_frame_rate(8000).set_channels(1)
        audio_sample_bytes = audio.raw_data

        # 5️⃣ Convert audio_sample_16_bit → μ-law
        ulaw_bytes = audioop.lin2ulaw(audio_sample_bytes, 2)

        # 6️⃣ Mark the AI as speaking
        self.ai_speaking = True
        self.interrupt_requested = False

        # 7️⃣ SPAWN THE TTS SENDER IN A SEPARATE GREENLET
        self.tts_greenlet = gevent.spawn(self._tts_sender, ulaw_bytes)


    # 🟢 ADDED NEW METHOD
    def _tts_sender(self, ulaw_bytes):
        chunk_size = 160  # 20ms at 8kHz μ-law

        log.info(f"🔊 Streaming {len(ulaw_bytes)} bytes of μ-law audio to Twilio...")

        for i in range(0, len(ulaw_bytes), chunk_size):

            # 🟢 INTERRUPT SUPPORT
            if self.interrupt_requested:
                log.info("🛑 TTS stopped due to interrupt")
                break

            chunk = ulaw_bytes[i:i + chunk_size]
            payload = base64.b64encode(chunk).decode("utf-8")

            self.ws.send(json.dumps({
                "event": "media",
                "streamSid": self.stream_sid,
                "media": {"payload": payload}
            }))

            gevent.sleep(0.02)  # 🟢 allow on_message() to run

    def play_test_tone(self):
        if not self.stream_sid:
            log.warning("No streamSid set; cannot send test tone.")
            return

        log.info("🔔 Playing test tone to Twilio...")

        rate = 8000
        duration = 1.0
        freq = 440

        samples = (np.sin(2 * np.pi * np.arange(rate * duration) * freq / rate) * 32767).astype(np.int16)
        audio_sample_bytes = samples.tobytes()
        ulaw_bytes = audioop.lin2ulaw(audio_sample_bytes, 2)

        for i in range(0, len(ulaw_bytes), 160):
            chunk = ulaw_bytes[i:i + 160]
            payload = base64.b64encode(chunk).decode()

            frame = {
                "event": "media",
                "streamSid": self.stream_sid,
                "media": {"payload": payload}
            }

            self.ws.send(json.dumps(frame))
            gevent.sleep(0.02)

        log.info("✅ Finished sending test tone to Twilio.")

# ---------------------------------------------------------
# COMBINE FLASK + WEBSOCKET ROUTES
# ---------------------------------------------------------
ws_app = Resource(OrderedDict([
    ('/twiml', app),                 # HTTP → Flask
    ('/stream', TwilioMediaStream),  # WS → WebSocket handler
]))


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
