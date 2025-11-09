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

        # 🔁 Convert μ-law (8-bit) → linear PCM16
        pcm_frames = audioop.ulaw2lin(frames, 2)  # 2 bytes/sample = 16-bit

        # 📝 Write WAV header with proper parameters
        with wave.open(file_path, "wb") as wf:
            wf.setnchannels(1)  # mono
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(8000)  # Twilio audio rate
            wf.writeframes(pcm_frames)

        print(f"✅ Saved high-quality audio: {file_path}")
        filename = filename.replace(".wav", "_16k.wav")
        output_path = f"{self.audio_files_path}/{filename}"
        audio = AudioSegment.from_wav(file_path)
        audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
        audio.export(output_path, format="wav")
        print(f"🔄 Resampled to 16kHz: {output_path}")

        return filename

twilio_tools = TwilioTools()