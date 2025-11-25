import os
import logging
import boto3
import asyncio
import soundfile as sf
from io import BytesIO
from dotenv import load_dotenv
from pathlib import Path
from elevenlabs.client import ElevenLabs
from amazon_transcribe.client import TranscribeStreamingClient
from amazon_transcribe.handlers import TranscriptResultStreamHandler
from amazon_transcribe.model import TranscriptEvent
from google import genai
from google.cloud import texttospeech
# ------------------------------------------------------------
# ENV Loader (unchanged)
# ------------------------------------------------------------
possible_paths = [
    Path(__file__).parent.parent / '.env',
    Path(__file__).parent / '.env',
    Path('.env'),
    Path('..') / '.env',
]
for env_path in possible_paths:
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)
        print(f"Loaded .env from: {env_path}")
        break
else:
    print("No .env file found in any common locations")


# ------------------------------------------------------------
# VoiceEngine Class
# ------------------------------------------------------------
class VoiceEngine:
    def __init__(self):
        self.tts_engine = os.getenv("TTS_ENGINE", "elevenlabs")
        self.stt_engine = os.getenv("STT_ENGINE", "elevenlabs")
        self.log = logging.getLogger("VoiceEngine")

        # --- TTS/STT clients ---
        if self.tts_engine == "polly" or self.stt_engine == "polly":
            self.polly = boto3.client("polly", region_name="us-east-1")

        if self.tts_engine == "gemini" or self.stt_engine == "gemini":
            api_key = os.getenv("GOOGLE_API_KEY")
            self.gemini_client = genai.Client(api_key=api_key)
            self.tts_client = texttospeech.TextToSpeechClient(api_key=api_key)
            self.voice_name = "en-US-Neural2-C"
            self.language_code = "en-US"
            self.log = logging.getLogger("VoiceEngine")


        if self.tts_engine == "elevenlabs" or self.stt_engine == "elevenlabs":
            api_key = os.getenv("ELEVENLABS_API_KEY")
            if not api_key:
                raise ValueError("ELEVENLABS_API_KEY environment variable is required")
            self.eleven_client = ElevenLabs(api_key=api_key)
            self.voice_id = os.getenv("ELEVENLABS_VOICE_ID", "OFHP1Qg30FPoNfkUFFlA")
            self.model_id = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")

    # ------------------------------------------------------------
    # 🔊 Speech-to-Text (Unified Entry Point)
    # ------------------------------------------------------------
    def transcribe(self, wav_buffer):
        print(f"Transcribing with {self.stt_engine}")
        if self.stt_engine == "polly":
            return self._transcribe_polly(wav_buffer)
        elif self.stt_engine == "elevenlabs":
            return self._transcribe_elevenlabs(wav_buffer)
        elif self.stt_engine == "gemini":
            return self._transcribe_gemini(wav_buffer)
        else:
            raise ValueError(f"Unsupported STT_ENGINE: {self.stt_engine}")

    # ------------------------------------------------------------
    # 🧠 Amazon Transcribe Streaming (low-latency, no S3)
    # ------------------------------------------------------------
    def _transcribe_polly(self, wav_buffer):
        """Transcribe WAV buffer using Amazon Transcribe Streaming (async under the hood)."""

        async def _run_stream():
            client = TranscribeStreamingClient(region="us-east-1")
            stream = await client.start_stream_transcription(
                language_code=os.getenv("POLLY_LANG", "en-US"),
                media_sample_rate_hz=16000,
                media_encoding="pcm",
            )

            results = []

            # Generator to yield PCM audio chunks from wav_buffer
            def pcm_chunks():
                wav_buffer.seek(0)
                with sf.SoundFile(wav_buffer, "r") as f:
                    for block in f.blocks(blocksize=1024, dtype="int16"):
                        yield block.tobytes()

            async def write_chunks():
                for chunk in pcm_chunks():
                    await stream.input_stream.send_audio_event(audio_chunk=chunk)
                await stream.input_stream.end_stream()

            # Handle AWS streaming transcript events
            class MyEventHandler(TranscriptResultStreamHandler):
                async def handle_transcript_event(self, event: TranscriptEvent):
                    for result in event.transcript.results:
                        if not result.is_partial:
                            for alt in result.alternatives:
                                results.append(alt.transcript)

            handler = MyEventHandler(stream.output_stream)
            await asyncio.gather(write_chunks(), handler.handle_events())
            return " ".join(results)

        # Run the async transcription synchronously
        return asyncio.run(_run_stream())

    # ------------------------------------------------------------
    # 🧠 ElevenLabs STT (unchanged)
    # ------------------------------------------------------------
    def _transcribe_elevenlabs(self, wav_buffer):
        transcription = self.eleven_client.speech_to_text.convert(
            file=wav_buffer,
            model_id="scribe_v1",
            language_code="eng",  # or None for auto-detect
            diarize=False,
            tag_audio_events=False,
        )
        return transcription.text

    def _transcribe_gemini(self, wav_buffer) :
        """
        Transcribes audio from an in-memory WAV buffer using Gemini 2.5.
        Returns plain text transcription.
        """
        # Upload buffer to Gemini Files API
        uploaded = self.gemini_client.files.upload(file=wav_buffer,
                                                    config = {'mimeType': 'audio/wav'}
                                                    )

        # Request transcription
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",  # or gemini-2.5-pro for higher accuracy
            contents=["Transcribe this audio:", uploaded],
        )

        # Return just the text output
        return response.text.strip() if response and response.text else ""

    # ------------------------------------------------------------
    # 🗣️ Text-to-Speech (Unified Entry Point)
    # ------------------------------------------------------------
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
        elif self.tts_engine == "gemini":
            return self._generate_gemini_tts(text)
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

    def _generate_gemini_tts(self, text: str) -> bytes:
        """Generate TTS using Google Cloud Text-to-Speech (Gemini ecosystem)"""
        self.log.info(f"🧠 Using Google Cloud TTS (voice={self.voice_name}, lang={self.language_code})")

        synthesis_input = texttospeech.SynthesisInput(text=text)

        voice_params = texttospeech.VoiceSelectionParams(
            language_code=self.language_code,
            name=self.voice_name,
            ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL,
        )

        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,  # WAV/PCM
            speaking_rate=1.0,
        )

        response = self.tts_client.synthesize_speech(
            input=synthesis_input,
            voice=voice_params,
            audio_config=audio_config,
        )

        # Return audio bytes (like ElevenLabs)
        return response.audio_content
voice_engine = VoiceEngine()