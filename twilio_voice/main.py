# ---------------------------------------------------------
# PATCH FIRST — Required for WS to work Hany
# ---------------------------------------------------------
from gevent import monkey
import gevent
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
from pydub import AudioSegment
import time
import numpy as np, base64, audioop, json, time
import boto3

#TTS_ENGINE = "polly"
TTS_ENGINE = "elevenlabs"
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

VOICE_ID = "OFHP1Qg30FPoNfkUFFlA"
MODEL_ID = "eleven_flash_v2_5"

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
    response.say(ai_tools.first_message())

    # 🔁 BIDIRECTIONAL stream
    with response.connect() as connect:
        connect.stream(
            url="wss://twilio-websocket.polydial.com/stream"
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
    SILENCE_THRESHOLD = 200         # RMS threshold
    SILENCE_FRAMES = 80             # 8 frames ≈ 1 second of silence
    INTERRUPT_THRESHOLD = 30  # 🟢 ADDED (low threshold for barge-in)
    def on_open(self):
        self.audio_buffer = bytearray()
        self.silence_counter = 0
        self.segment_index = 1
        self.call_sid = None
        self.from_number = None
        self.to_number = None
        self.stream_sid = None  # 👈 ADD THIS
        # AI speaking state
        self.ai_speaking = False
        self.interrupt_requested = False
        self.tts_greenlet = None  # 🟢 ADDED
        log.info("WebSocket connected from Twilio")
        self.polly = boto3.client("polly", region_name="us-east-1")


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
            self.play_test_tone()

        elif event == "media":
            # Extract base64 payload
            payload = data["media"]["payload"]
            mulaw_audio = base64.b64decode(payload)
            # Convert μ-law → PCM16
            pcm = audioop.ulaw2lin(mulaw_audio, 2)
            # RMS (volume level)
            rms = audioop.rms(pcm, 2)

            # INTERRUPT: User talks while AI is speaking
            # 🔴 OLD: if self.ai_speaking and rms > self.SILENCE_THRESHOLD:
            # if self.ai_speaking and rms > self.INTERRUPT_THRESHOLD:  # 🟡 MODIFIED
            #     log.info("🚨 Interrupt: Caller started speaking during AI output")
            #     self.interrupt_requested = True
            #     self.audio_buffer = bytearray()
            #     self.silence_counter = 0
            #     return

            # Silence detection
            if rms < self.SILENCE_THRESHOLD:
                self.silence_counter += 1
                self.ai_speaking = False
                self.interrupt_requested = False
            else:
                self.silence_counter = 0
                # Append to buffer
                self.audio_buffer.extend(pcm)
                self.ai_speaking = True
                self.interrupt_requested = True

            # If silence period reached → split file
            if self.silence_counter >= self.SILENCE_FRAMES:
                if len(self.audio_buffer) > 0:
                    log.info(f"Transcribe Segment :")
                    log.info(f"  CallSid = {self.call_sid}")
                    #self.save_wav()
                    user_input = self.transcribe_segment()
                    log.info(f"📝 Segment {self.segment_index} : {user_input}")
                    if user_input is not None:
                        ai_response = conversation.handle_user_input(user_input)
                        log.info(f"📝 AI Response : {ai_response}")
                        self.play_tts_to_twilio(ai_response)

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

    def play_tts_to_twilio(self, text):
        """Generate TTS audio and stream it to Twilio in a separate greenlet."""
        log.info(f"🎤 Generating and streaming TTS to Twilio: {text}")
        log.info(f"🎤 Stream_sid: {self.stream_sid}")

        # 🛑 1. STOP ANY PREVIOUS TTS IF IT'S STILL RUNNING
        self.interrupt_requested = False
        if self.tts_greenlet is not None and not self.tts_greenlet.dead:
            log.info("🛑 Killing previous TTS greenlet")
            gevent.sleep(0)  # give old greenlet a chance to exit

        # reset for new TTS
        #self.interrupt_requested = False

        # # 2️⃣ Generate TTS (blocking)
        # audio_stream = eleven_client.text_to_speech.convert(
        #     voice_id=VOICE_ID,
        #     model_id=MODEL_ID,
        #     text=text
        # )
        # audio_bytes = b"".join(audio_stream)

        # 2️⃣ Generate TTS audio (MP3)
        audio_bytes = self._generate_tts_bytes(text)

        # 3️⃣ Decode MP3 → PCM
        audio = AudioSegment.from_file(BytesIO(audio_bytes), format="mp3")

        # (optional) save original full-quality WAV
        os.makedirs("twilio_voice/recordings", exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        debug_path = f"twilio_voice/recordings/tts_{ts}.wav"
        audio.export(debug_path, format="wav")
        log.info(f"💾 Saved TTS WAV for debugging: {debug_path}")

        # 4️⃣ Downsample to 8kHz mono (Twilio format)
        audio = audio.set_frame_rate(8000).set_channels(1)
        pcm_bytes = audio.raw_data

        # 5️⃣ Convert PCM → μ-law
        ulaw_bytes = audioop.lin2ulaw(pcm_bytes, 2)

        # 6️⃣ Mark the AI as speaking
        self.ai_speaking = True
        self.interrupt_requested = False

        # 7️⃣ SPAWN THE TTS SENDER IN A SEPARATE GREENLET
        self.tts_greenlet = gevent.spawn(self._tts_sender, ulaw_bytes)

    # ----------------------------------------------------------
    # 🎧 Internal method: choose engine and fetch MP3 bytes
    # ----------------------------------------------------------
    def _generate_tts_bytes(self, text):
        if TTS_ENGINE == "polly":
            VOICE_ID = os.getenv("POLLY_VOICE_ID", "Joanna")
            ENGINE = os.getenv("POLLY_ENGINE", "neural")
            LANGUAGE = os.getenv("POLLY_LANG", "en-US")

            log.info(f"🧠 Using Amazon Polly (voice={VOICE_ID}, engine={ENGINE})")
            response = self.polly.synthesize_speech(
                Text=text,
                VoiceId=VOICE_ID,
                OutputFormat="mp3",
                Engine=ENGINE,
                LanguageCode=LANGUAGE
            )
            return response["AudioStream"].read()

        elif TTS_ENGINE == "elevenlabs":
            VOICE_ID = "OFHP1Qg30FPoNfkUFFlA"
            MODEL_ID = "eleven_flash_v2_5"
            log.info(f"🧠 Using ElevenLabs (voice={VOICE_ID}, model={MODEL_ID})")
            audio_stream = eleven_client.text_to_speech.convert(
                voice_id=VOICE_ID,
                model_id=MODEL_ID,
                text=text
            )
            return b"".join(audio_stream)
        else:
            raise ValueError(f"Unsupported TTS_ENGINE: {TTS_ENGINE}")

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
        pcm_bytes = samples.tobytes()
        ulaw_bytes = audioop.lin2ulaw(pcm_bytes, 2)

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
