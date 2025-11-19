from flask import Flask, request
from flask_socketio import SocketIO, emit
import logging
import json
import base64
from twilio.twiml.voice_response import VoiceResponse

# Configure logging
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("TwilioVoice")

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'

# Initialize SocketIO with async_mode='eventlet'
socketio = SocketIO(app,
                    cors_allowed_origins="*",
                    async_mode='eventlet',
                    logger=True,
                    engineio_logger=True)


@app.route('/twiml', methods=['POST'])
def twiml():
    log.info("🎯 TwiML endpoint hit!")

    # Log the incoming request data from Twilio
    log.info(f"Twilio Request: {dict(request.form)}")

    resp = VoiceResponse()

    # Create the stream with the correct URL
    stream_url = "wss://twilio.polydial.com/stream"
    log.info(f"🔗 Setting up stream with URL: {stream_url}")

    resp.start().stream(url=stream_url)
    resp.pause(length=3600)  # Keep call open for 1 hour

    twiml_response = str(resp)
    log.info(f"📞 TwiML Response:\n{twiml_response}")

    return twiml_response


@socketio.on('connect')
def handle_connect():
    log.info("✅ WebSocket connected - Twilio media stream started")
    emit('response', {'data': 'Connected to media stream'})


@socketio.on('disconnect')
def handle_disconnect():
    log.info("❌ WebSocket disconnected - Twilio media stream ended")


@socketio.on('message')
def handle_message(data):
    """Handle incoming messages from Twilio Media Stream"""
    try:
        if isinstance(data, str):
            message_data = json.loads(data)
        else:
            message_data = data

        event_type = message_data.get('event', 'unknown')

        if event_type == 'connected':
            log.info("🔗 Media Stream: Connected")

        elif event_type == 'start':
            log.info("🎙️ Media Stream: Started")
            log.info(f"Stream details: {message_data}")

        elif event_type == 'media':
            # This is where audio data comes in
            media_data = message_data.get('media', {})
            sequence_number = media_data.get('track', 'unknown')
            payload = media_data.get('payload', '')

            # Decode and process audio if needed
            if payload:
                audio_bytes = base64.b64decode(payload)
                log.debug(f"🎵 Audio chunk received - Sequence: {sequence_number}, Size: {len(audio_bytes)} bytes")

        elif event_type == 'stop':
            log.info("⏹️ Media Stream: Stopped")

        else:
            log.info(f"📨 Unknown event type: {event_type}")

    except json.JSONDecodeError as e:
        log.error(f"❌ JSON decode error: {e}")
    except Exception as e:
        log.error(f"❌ Error processing message: {e}")


@app.route('/health', methods=['GET'])
def health_check():
    return {'status': 'healthy', 'service': 'twilio-voice'}, 200


if __name__ == '__main__':
    log.info("🚀 Starting Twilio Voice Server on port 8000...")
    socketio.run(app,
                 host='0.0.0.0',
                 port=8000,
                 debug=True,
                 log_output=True,
                 use_reloader=False)