# ---------------------------------------------------------
# PATCH FIRST — Required for WS to work Hany
# ---------------------------------------------------------
from gevent import monkey
monkey.patch_all()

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

AUDIO_DIR = "recordings"
os.makedirs(AUDIO_DIR, exist_ok=True)


# Flask app for HTTP routes
app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("MediaWS")


# ---------------------------------------------------------
# TwiML ENDPOINT (HTTP ONLY)
# ---------------------------------------------------------
@app.route('/twiml', methods=['POST'])
def twiml():
    print("TwiML endpoint hit!")
    resp = VoiceResponse()

    resp.say("Connected to your AI assistant.")

    resp.start().stream(
        url="wss://twilio-websocket.polydial.com/stream"
    )

    resp.pause(length=3600)

    print("===== TwiML Sent =====")
    print(str(resp))
    print("=======================")

    return Response(str(resp), mimetype="text/xml")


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

        if event == "start":
            log.info("Media stream started")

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
                    self.save_wav()
                    self.audio_buffer = bytearray()
                    self.segment_index += 1
                self.silence_counter = 0

        elif event == "stop":
            log.info("Twilio ended stream — saving WAV")
            self.save_wav()
            self.ws.close()

    def save_wav(self):
        """Save buffered audio as a proper WAV file."""
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"call_{timestamp}_{self.segment_index}.wav"
        file_path = os.path.join(AUDIO_DIR, filename)

        with wave.open(file_path, "wb") as wf:
            wf.setnchannels(1)          # mono
            wf.setsampwidth(2)          # 16-bit PCM
            wf.setframerate(8000)       # Twilio sample rate
            wf.writeframes(self.audio_buffer)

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
