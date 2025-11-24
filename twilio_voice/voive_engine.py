import os
import logging
import boto3
from elevenlabs.client import ElevenLabs
from io import BytesIO
from dotenv import load_dotenv
from pathlib import Path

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

class VoiceEngine:
    def __init__(self):
        self.tts_engine = os.getenv("TTS_ENGINE", "elevenlabs")
        self.log = logging.getLogger("VoiceEngine")

        # Initialize TTS clients based on engine
        if self.tts_engine == "polly":
            self.polly = boto3.client("polly", region_name="us-east-1")
        elif self.tts_engine == "elevenlabs":
            api_key = os.getenv("ELEVENLABS_API_KEY")
            if not api_key:
                raise ValueError("ELEVENLABS_API_KEY environment variable is required")
            self.eleven_client = ElevenLabs(api_key=api_key)
            self.voice_id = os.getenv("ELEVENLABS_VOICE_ID", "OFHP1Qg30FPoNfkUFFlA")
            self.model_id = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")
        else:
            raise ValueError(f"Unsupported TTS_ENGINE: {self.tts_engine}")

    def generate_tts_bytes(self, text):
        """
        Generate TTS audio bytes from text using the configured TTS engine.

        Args:
            text (str): The text to convert to speech

        Returns:
            bytes: The generated audio data in MP3 format
        """
        if self.tts_engine == "polly":
            return self._generate_polly_tts(text)
        elif self.tts_engine == "elevenlabs":
            return self._generate_elevenlabs_tts(text)
        else:
            raise ValueError(f"Unsupported TTS_ENGINE: {self.tts_engine}")

    def _generate_polly_tts(self, text):
        """Generate TTS using Amazon Polly"""
        voice_id = os.getenv("POLLY_VOICE_ID", "Joanna")
        engine = os.getenv("POLLY_ENGINE", "neural")
        language = os.getenv("POLLY_LANG", "en-US")

        self.log.info(f"🧠 Using Amazon Polly (voice={voice_id}, engine={engine})")
        response = self.polly.synthesize_speech(
            Text=text,
            VoiceId=voice_id,
            OutputFormat="mp3",
            Engine=engine,
            LanguageCode=language
        )
        return response["AudioStream"].read()

    def _generate_elevenlabs_tts(self, text):
        """Generate TTS using ElevenLabs"""
        self.log.info(f"🧠 Using ElevenLabs (voice={self.voice_id}, model={self.model_id})")
        audio_stream = self.eleven_client.text_to_speech.convert(
            voice_id=self.voice_id,
            model_id=self.model_id,
            text=text
        )
        return b"".join(audio_stream)

voice_engine = VoiceEngine()