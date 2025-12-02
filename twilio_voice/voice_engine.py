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
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
import wave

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
def _init_pool():
    # This function runs in each worker process
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)

class VoiceEngine:
    _process_pool = None

    def __init__(self):
        self.tts_engine = os.getenv("TTS_ENGINE", "elevenlabs")
        self.stt_engine = os.getenv("STT_ENGINE", "elevenlabs")
        self.log = logging.getLogger("VoiceEngine")

        # Initialize process pool if not already done
        if VoiceEngine._process_pool is None:
            VoiceEngine._init_process_pool()

        # --- TTS/STT clients ---
        if self.tts_engine == "polly" or self.stt_engine == "polly":
            self.polly = boto3.client("polly", region_name="us-east-1")

        if self.tts_engine == "gemini" or self.stt_engine == "gemini":
            api_key = os.getenv("GOOGLE_API_KEY")
            self.gemini_client = genai.Client(api_key=api_key)
            self.voice_name = "en-US-Neural2-C"
            self.language_code = "en-US"

        if self.tts_engine == "elevenlabs" or self.stt_engine == "elevenlabs":
            api_key = os.getenv("ELEVENLABS_API_KEY")
            if not api_key:
                raise ValueError("ELEVENLABS_API_KEY environment variable is required")
            self.eleven_client = ElevenLabs(api_key=api_key)
            self.voice_id = os.getenv("ELEVENLABS_VOICE_ID", "OFHP1Qg30FPoNfkUFFlA")
            self.model_id = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")

    @classmethod
    def _init_process_pool(cls):
        if cls._process_pool is None:
            # Use half the available CPUs, but at least 1
            max_workers = max(1, multiprocessing.cpu_count() // 2)
            cls._process_pool = ProcessPoolExecutor(
                max_workers=max_workers,
                initializer=_init_pool
            )

    @classmethod
    def shutdown(cls):
        if cls._process_pool is not None:
            cls._process_pool.shutdown(wait=True)
            cls._process_pool = None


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

    def _transcribe_gemini(self, wav_buffer):
        """
        Transcribes audio from an in-memory WAV buffer using Gemini 2.5.
        Returns plain text transcription.
        """
        wav_buffer.seek(0)
        # 1️⃣ Upload the audio file
        uploaded = self.gemini_client.files.upload(file=wav_buffer,
            content_type="audio/wav" )
        # 2️⃣ Request transcription
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=["Transcribe this audio precisely and return only the text.", uploaded],
        )

        # 3️⃣ Extract plain text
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
        """Generate TTS using Amazon Polly in a separate process"""
        voice_id = os.getenv("POLLY_VOICE_ID", "Joanna")
        engine = os.getenv("POLLY_ENGINE", "neural")
        language = os.getenv("POLLY_LANG", "en-US")

        self.log.info(f"🧠 Using Amazon Polly (voice={voice_id}, engine={engine})")

        # Submit the TTS generation to the process pool
        future = VoiceEngine._process_pool.submit(
            self._generate_polly_tts_worker,
            text, voice_id, engine, language
        )

        try:
            # Wait for the result with a timeout
            return future.result(timeout=10)  # 10 second timeout
        except Exception as e:
            self.log.error(f"Error in TTS generation: {str(e)}")
            return self._generate_fallback_audio()

    @staticmethod
    def _generate_polly_tts_worker(text, voice_id, engine, language):
        """Worker function that runs in a separate process"""
        # Create a new client in the worker process
        polly = boto3.client("polly", region_name="us-east-1")

        try:
            response = polly.synthesize_speech(
                Text=text,
                VoiceId=voice_id,
                OutputFormat="mp3",
                Engine=engine,
                LanguageCode=language
            )
            return response["AudioStream"].read()
        except Exception as e:
            raise Exception(f"Polly TTS generation failed: {str(e)}")

    def _generate_elevenlabs_tts(self, text):
        """Generate TTS using ElevenLabs in a separate process"""
        voice_id = os.getenv("ELEVENLABS_VOICE_ID", "OFHP1Qg30FPoNfkUFFlA")
        model_id = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")

        self.log.info(f"🧠 Using ElevenLabs (voice={voice_id}, model={model_id})")

        # Submit the TTS generation to the process pool
        future = VoiceEngine._process_pool.submit(
            self._generate_elevenlabs_tts_worker,
            text, voice_id, model_id, os.getenv("ELEVENLABS_API_KEY")
        )

        try:
            # Wait for the result with a timeout
            return future.result(timeout=10)  # 10 second timeout
        except Exception as e:
            self.log.error(f"Error in ElevenLabs TTS generation: {str(e)}")
            return self._generate_fallback_audio()

    @staticmethod
    def _generate_elevenlabs_tts_worker(text, voice_id, model_id, api_key):
        """Worker function that runs in a separate process"""
        from elevenlabs.client import ElevenLabs

        try:
            # Create a new client in the worker process
            client = ElevenLabs(api_key=api_key)

            # Generate the audio
            audio_stream = client.text_to_speech.convert(
                voice_id=voice_id,
                model_id=model_id,
                text=text
            )
            return b"".join(audio_stream)
        except Exception as e:
            raise Exception(f"ElevenLabs TTS generation failed: {str(e)}")

    def _generate_gemini_tts(self, text: str) -> bytes:
        """Generate TTS using Google Cloud Text-to-Speech in a separate process"""
        voice_name = "en-US-Neural2-C"
        language_code = "en-US"

        self.log.info(f"🧠 Using Google Cloud TTS (voice={voice_name}, lang={language_code})")

        # Submit the TTS generation to the process pool
        future = VoiceEngine._process_pool.submit(
            self._generate_gemini_tts_worker,
            text, voice_name, language_code, os.getenv("GOOGLE_API_KEY")
        )

        try:
            # Wait for the result with a timeout
            return future.result(timeout=10)  # 10 second timeout
        except Exception as e:
            self.log.error(f"Error in Google TTS generation: {str(e)}")
            return self._generate_fallback_audio()

    @staticmethod
    def _generate_gemini_tts_worker(text, voice_name, language_code, api_key):
        """Worker function that runs in a separate process"""
        from google.cloud import texttospeech

        try:
            # Create a new client in the worker process
            client = texttospeech.TextToSpeechClient(api_key=api_key)

            # Generate the audio
            synthesis_input = texttospeech.SynthesisInput(text=text)

            voice_params = texttospeech.VoiceSelectionParams(
                language_code=language_code,
                name=voice_name,
                ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL,
            )

            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.LINEAR16,  # WAV/PCM
                speaking_rate=1.0,
            )

            response = client.synthesize_speech(
                input=synthesis_input,
                voice=voice_params,
                audio_config=audio_config,
            )

            return response.audio_content
        except Exception as e:
            raise Exception(f"Google TTS generation failed: {str(e)}")

voice_engine = VoiceEngine()