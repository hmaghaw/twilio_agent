import os
import requests
from dotenv import load_dotenv
import uuid
import logging

load_dotenv()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
#VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # Default voice ID
VOICE_ID = "ocqVw6LVSdCxCra4XhMH"  # Default voice ID
MODEL_ID = "eleven_multilingual_v2"
TWILIO_URL = os.getenv('TWILIO_URL')

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)
class ElevenLabsTools():
    def __init__(self):
        self.audio_files_path = self.get_audio_files_path()

    def get_audio_files_path(self):
        base_dir = os.path.dirname(__file__)
        audio_files_path = os.path.join(base_dir, "audio").replace("\\", "/")
        return audio_files_path

    def transcribe_elevenlabs(self, file_name: str) -> dict:
        """
        Send a WAV file to ElevenLabs Speech-to-Text and return the transcribed text.
        """
        url = "https://api.elevenlabs.io/v1/speech-to-text"
        headers = {"xi-api-key": ELEVENLABS_API_KEY}
        data = {"model_id": "scribe_v1"}
        success = True
        error = ""
        try:
            file_path = f"{self.audio_files_path}/{file_name}"
            with open(file_path, "rb") as f:
                files = {"file": f}
                response = requests.post(url, headers=headers, data=data, files=files)

            if response.status_code == 200:
                result = response.json()
                text = result.get("text", "").strip()
                print(f"🗣️ Transcribed: {text}")

            else:
                error = f"❌ Transcription failed: {response.text}"
                text = ""
                success = False
        except Exception as e:
            error = f"⚠️ Error during transcription: {e}"
            text = ""
            success = False

        return {
            "success": success,
            "text": text,
            "error": error
        }

    def elevenlabs_tts_to_wav(self, text: str) -> str:
        """
        Send text to ElevenLabs TTS, save as WAV, and return the file path.
        Output folder: twilio_voice/audio/tts_<uuid>.wav
        """
        if not text or not text.strip():
            raise ValueError("Cannot synthesize empty text")

        # Folder: twilio_voice/audio (relative to this file)
        base_dir = os.path.dirname(__file__)
        audio_dir = os.path.join(base_dir, "audio")
        os.makedirs(audio_dir, exist_ok=True)

        # ElevenLabs TTS endpoint
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"

        headers = {
            "xi-api-key": ELEVENLABS_API_KEY,
            "Accept": "audio/wav",
            "Content-Type": "application/json",
        }

        payload = {
            "text": text,
            "model_id": MODEL_ID,
            # Optional: tune as needed
            # "voice_settings": {
            #     "stability": 0.5,
            #     "similarity_boost": 0.8
            # }
        }

        # Request audio from ElevenLabs
        resp = requests.post(url, headers=headers, json=payload, stream=True)

        if resp.status_code != 200:
            raise RuntimeError(f"ElevenLabs TTS failed: {resp.status_code} {resp.text}")

        # Save as unique WAV file
        filename = f"el_tts_{uuid.uuid4().hex}.wav"
        file_path = f"{self.audio_files_path}/{filename}"
        file_uri = f"https://{TWILIO_URL}/audio/{filename}"
        with open(file_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=4096):
                if chunk:
                    f.write(chunk)

        print(f"✅ ElevenLabs TTS saved WAV: {file_path}")
        return file_uri


eleven_labs_tools = ElevenLabsTools()
# text = e.transcribe_elevenlabs("el_tts_2e65f46afb0f47afbd4f3b4a18b7c07d.wav")
# print(text)
if __name__ == "__main__":
    fileuri = eleven_labs_tools.elevenlabs_tts_to_wav("Mishmesh is a nice cat!")
    print(fileuri)