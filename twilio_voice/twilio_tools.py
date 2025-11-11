import os
from twilio.rest import Client
from datetime import datetime, timezone
import audioop
import wave
from pydub import AudioSegment
from dotenv import load_dotenv
import logging
from twilio.twiml.voice_response import VoiceResponse
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

load_dotenv()
twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'),
    os.getenv('TWILIO_AUTH_TOKEN')
)
TWILIO_URL = os.getenv('TWILIO_URL')

class TwilioTools:
    def __init__(self):
        base_dir = os.path.dirname(__file__)
        self.audio_files_path = os.path.join(base_dir, "audio").replace("\\", "/")

    def talk(self, call_sid, audio_url, call_state=None):
        """Play an audio file to an active call using TwiML Play verb"""
        if call_state is None:
            logger.error("Call state is required")
            return False

        try:
            # Create a new response that includes both the audio and reconnects the WebSocket
            response = VoiceResponse()

            # Play the audio
            response.play(audio_url)

            # Reconnect the WebSocket stream
            start = Start()
            stream = Stream(url=f"wss://{os.getenv('TWILIO_URL')}/stream")
            stream.parameter(name="call_sid", value=call_sid)
            start.append(stream)
            response.append(start)

            # Keep the call open
            response.pause(length=600)  # 10 minutes max

            # Update the call with the new TwiML
            twilio_client.calls(call_sid).update(
                twiml=str(response)
            )
            return True
        except Exception as e:
            logger.error(f"Error in talk(): {e}")
            return False

    def save_twilio_audio(self, frames: bytearray) -> str:
        """
        Save Twilio μ-law audio to a standard 16-bit PCM WAV file.
        Converts μ-law to linear PCM while maintaining audio quality.
        """
        try:
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            filename = f"call_{timestamp}.wav"
            file_path = os.path.join(self.audio_files_path, filename)

            # Convert μ-law to 16-bit PCM
            pcm_frames = audioop.ulaw2lin(frames, 2)  # 2 bytes per sample for 16-bit

            # Save as 16-bit PCM WAV
            with wave.open(file_path, "wb") as wf:
                wf.setnchannels(1)  # Mono
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(8000)  # 8kHz sample rate
                wf.setcomptype('NONE', 'not compressed')
                wf.writeframes(pcm_frames)

            logger.info(f"✅ Saved 16-bit PCM audio: {file_path}")
            return filename

        except Exception as e:
            logger.error(f"❌ Error saving audio: {e}", exc_info=True)
            raise

twilio_tools = TwilioTools()