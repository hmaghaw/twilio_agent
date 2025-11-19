# ---------------------------------------------------------
# PATCH FIRST — Required for WS to work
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

    def on_open(self):
        log.info("WebSocket connected from Twilio")

    def on_message(self, message):
        if message is None:
            return

        data = json.loads(message)
        event = data.get("event")

        if event == "connected":
            log.info("Twilio WS handshake complete")

        elif event == "start":
            log.info(f"Media stream started: {data}")

        elif event == "media":
            # You can add audio handling here
            pass

        elif event == "stop":
            log.info("Call ended")
            self.ws.close()

    def on_close(self, reason):
        log.info(f"WebSocket closed: {reason}")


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
