import os
from twilio.rest import Client
from datetime import datetime, timezone
import audioop
import wave
from pydub import AudioSegment

twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'),
    os.getenv('TWILIO_AUTH_TOKEN')
)

class TwilioTools:
    def __init__(self):
        base_dir = os.path.dirname(__file__)
        self.audio_files_path = os.path.join(base_dir, "audio").replace("\\", "/")

    def talk(self, call_sid, audio_url):
        twilio_client.calls(call_sid).update(url=audio_url, method="GET")

    def save_twilio_audio(self, frames: bytearray):
        """
        Save Twilio μ-law PCM audio to a clear 16-bit PCM WAV file.
        """

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"{timestamp}.wav"
        file_path = f"{self.audio_files_path}/{filename}"

        # Decode μ-law → 16-bit PCM once here
        pcm_frames = audioop.ulaw2lin(frames, 2)

        with wave.open(file_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            wf.writeframes(pcm_frames)

        print(f"✅ Saved clean audio: {file_path}")

        return filename

twilio_tools = TwilioTools()