"""
Standalone STT Testing Module
Test all STT providers with the same audio file

Tests:
1. Full file transcription (WAV)
2. Chunked transcription (simulating Twilio WebSocket)
3. Real-time streaming transcription
4. Performance benchmarking
5. Language detection (Arabic, English, etc.)

Usage:
    python test_stt.py --provider all
    python test_stt.py --provider deepgram --file test.wav
    python test_stt.py --provider openai_whisper --language ar-SA
    python test_stt.py --provider gemini_2.5_flash --mode detect

Note: audioop is deprecated in Python 3.13+. For production, consider:
    - Using newer audio processing libraries (soundfile, pydub)
    - Or implementing μ-law conversion with numpy
"""

import os
import asyncio
import logging
import time
import base64
import wave
import warnings

# Suppress audioop deprecation warning (it's still functional)
warnings.filterwarnings('ignore', category=DeprecationWarning, module='audioop')
import audioop

from typing import Dict, Any, Optional, List
from pathlib import Path
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment
load_dotenv()


# ============================================================================
# STT Provider Implementations
# ============================================================================

class BaseSTTProvider:
    """Base class for STT providers"""

    def __init__(self):
        self.provider_name = "base"

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """
        Transcribe complete audio file

        Args:
            audio_path: Path to audio file
            language: Language code (e.g., 'en-US', 'ar-SA')

        Returns:
            Transcribed text
        """
        raise NotImplementedError

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """
        Transcribe streaming audio chunks

        Args:
            audio_chunks: List of audio chunk bytes
            language: Language code (e.g., 'en-US', 'ar-SA')

        Returns:
            Transcribed text
        """
        raise NotImplementedError

    async def detect_language(self, audio_path: str) -> str:
        """
        Detect the language of the audio file

        Args:
            audio_path: Path to audio file

        Returns:
            Detected language code (e.g., 'en-US', 'ar-SA')
        """
        raise NotImplementedError("Language detection not supported by this provider")


class TwilioSTT(BaseSTTProvider):
    """Twilio STT - Note: Twilio doesn't have direct API, only via Gather"""

    def __init__(self):
        self.provider_name = 'twilio'
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Twilio doesn't support direct file transcription"""
        return "⚠️ Twilio STT only works via Gather in phone calls"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Twilio doesn't support direct streaming transcription"""
        return "⚠️ Twilio STT only works via Gather in phone calls"


class OpenAIWhisperSTT(BaseSTTProvider):
    """OpenAI Whisper STT (supports Arabic and language detection)"""

    def __init__(self):
        from openai import AsyncOpenAI
        self.provider_name = 'openai_whisper'
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found")
        self.client = AsyncOpenAI(api_key=api_key)
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with Whisper (excellent Arabic support)"""
        try:
            # Extract language code (en-US -> en, ar-SA -> ar)
            lang_code = language.split('-')[0] if language else None

            with open(audio_path, 'rb') as audio_file:
                kwargs = {
                    'model': os.getenv('WHISPER_MODEL', 'whisper-1'),
                    'file': audio_file,
                }

                # Add language if specified, otherwise auto-detect
                if lang_code:
                    kwargs['language'] = lang_code

                transcript = await self.client.audio.transcriptions.create(**kwargs)

            return transcript.text
        except Exception as e:
            logger.error(f"❌ Whisper error: {e}")
            return f"ERROR: {str(e)}"

    async def detect_language(self, audio_path: str) -> str:
        """
        Detect language using Whisper
        Whisper can auto-detect 99+ languages including Arabic!
        """
        try:
            with open(audio_path, 'rb') as audio_file:
                # Use Whisper without language parameter to auto-detect
                transcript = await self.client.audio.transcriptions.create(
                    model=os.getenv('WHISPER_MODEL', 'whisper-1'),
                    file=audio_file,
                    # No language parameter = auto-detect
                )

            # Whisper returns the detected language in the response
            # Map common languages to full codes
            detected = transcript.language if hasattr(transcript, 'language') else 'en'

            language_map = {
                'en': 'en-US',
                'ar': 'ar-SA',
                'es': 'es-ES',
                'fr': 'fr-FR',
                'de': 'de-DE',
                'it': 'it-IT',
                'pt': 'pt-BR',
                'ru': 'ru-RU',
                'ja': 'ja-JP',
                'ko': 'ko-KR',
                'zh': 'zh-CN',
                'hi': 'hi-IN',
                'tr': 'tr-TR',
            }

            return language_map.get(detected, f"{detected}-{detected.upper()}")

        except Exception as e:
            logger.error(f"❌ Whisper language detection error: {e}")
            return "en-US"  # Fallback

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Whisper doesn't support streaming - combine chunks and transcribe"""
        import tempfile

        # Combine chunks into single audio
        combined_audio = b''.join(audio_chunks)

        # Convert μ-law to WAV with proper headers
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Convert μ-law back to linear PCM
            import audioop
            pcm_data = audioop.ulaw2lin(combined_audio, 2)  # 2 bytes per sample (16-bit)

            # Write properly formatted WAV file
            import wave
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)  # mono
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(8000)  # 8kHz (Twilio rate)
                wf.writeframes(pcm_data)

            # Now transcribe the properly formatted WAV
            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)


class DeepgramSTT(BaseSTTProvider):
    """Deepgram STT (excellent Arabic support and language detection)"""

    def __init__(self):
        try:
            from deepgram import DeepgramClient, PrerecordedOptions, LiveOptions
            self.DeepgramClient = DeepgramClient
            self.PrerecordedOptions = PrerecordedOptions
            self.LiveOptions = LiveOptions
        except ImportError:
            raise ImportError("deepgram-sdk not installed. Run: pip install deepgram-sdk")

        self.provider_name = 'deepgram'
        api_key = os.getenv('DEEPGRAM_API_KEY')
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY not found")
        self.client = self.DeepgramClient(api_key)
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with Deepgram (supports Arabic)"""
        try:
            with open(audio_path, 'rb') as audio_file:
                audio_data = audio_file.read()

            options = self.PrerecordedOptions(
                model=os.getenv('DEEPGRAM_MODEL', 'nova-2'),
                language=language.lower().replace('_', '-'),
                smart_format=True,
                punctuate=True,
                detect_language=False  # Explicit language provided
            )

            response = await self.client.listen.asyncrest.v('1').transcribe_file(
                {'buffer': audio_data, 'mimetype': 'audio/wav'},
                options
            )

            return response.results.channels[0].alternatives[0].transcript
        except Exception as e:
            logger.error(f"❌ Deepgram error: {e}")
            return f"ERROR: {str(e)}"

    async def detect_language(self, audio_path: str) -> str:
        """
        Detect language using Deepgram
        Deepgram supports 36+ languages including Arabic
        """
        try:
            with open(audio_path, 'rb') as audio_file:
                audio_data = audio_file.read()

            # Use language detection
            options = self.PrerecordedOptions(
                model=os.getenv('DEEPGRAM_MODEL', 'nova-2'),
                detect_language=True,  # Enable auto-detection
                smart_format=True,
                punctuate=True
            )

            response = await self.client.listen.asyncrest.v('1').transcribe_file(
                {'buffer': audio_data, 'mimetype': 'audio/wav'},
                options
            )

            # Deepgram returns detected language
            if hasattr(response.results.channels[0], 'detected_language'):
                detected = response.results.channels[0].detected_language
                logger.info(f"🌍 Deepgram detected language: {detected}")
                return detected

            return 'en-US'  # Fallback

        except Exception as e:
            logger.error(f"❌ Deepgram language detection error: {e}")
            return "en-US"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Deepgram supports real-time streaming"""
        try:
            # Combine chunks
            combined = b''.join(audio_chunks)

            # Convert μ-law to proper WAV
            import tempfile
            import audioop
            import wave

            with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
                temp_path = f.name

            try:
                # Convert μ-law to PCM
                pcm_data = audioop.ulaw2lin(combined, 2)

                # Write proper WAV file
                with wave.open(temp_path, 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(8000)
                    wf.writeframes(pcm_data)

                result = await self.transcribe_file(temp_path, language)
                return result
            finally:
                os.unlink(temp_path)

        except Exception as e:
            logger.error(f"❌ Deepgram streaming error: {e}")
            return f"ERROR: {str(e)}"


class AssemblyAISTT(BaseSTTProvider):
    """AssemblyAI STT"""

    def __init__(self):
        try:
            import assemblyai as aai
            self.aai = aai
        except ImportError:
            raise ImportError("assemblyai not installed. Run: pip install assemblyai")

        self.provider_name = 'assemblyai'
        api_key = os.getenv('ASSEMBLYAI_API_KEY')
        if not api_key:
            raise ValueError("ASSEMBLYAI_API_KEY not found")
        self.aai.settings.api_key = api_key
        self.transcriber = self.aai.Transcriber()
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with AssemblyAI"""
        try:
            config = self.aai.TranscriptionConfig(
                language_code=language.lower().replace('-', '_')
            )

            # AssemblyAI is sync, so we run in executor
            loop = asyncio.get_event_loop()
            transcript = await loop.run_in_executor(
                None,
                lambda: self.transcriber.transcribe(audio_path, config=config)
            )

            return transcript.text
        except Exception as e:
            logger.error(f"❌ AssemblyAI error: {e}")
            return f"ERROR: {str(e)}"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """AssemblyAI streaming - combine chunks for now"""
        import tempfile
        import audioop
        import wave

        combined = b''.join(audio_chunks)

        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Convert μ-law to PCM
            pcm_data = audioop.ulaw2lin(combined, 2)

            # Write proper WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(pcm_data)

            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)


class GoogleSTT(BaseSTTProvider):
    """Google Cloud Speech-to-Text"""

    def __init__(self):
        try:
            from google.cloud import speech
            self.speech = speech
        except ImportError:
            raise ImportError("google-cloud-speech not installed. Run: pip install google-cloud-speech")

        self.provider_name = 'google_stt'
        self.client = self.speech.SpeechClient()
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with Google STT"""
        try:
            with open(audio_path, 'rb') as audio_file:
                audio_content = audio_file.read()

            audio = self.speech.RecognitionAudio(content=audio_content)
            config = self.speech.RecognitionConfig(
                encoding=self.speech.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=16000,
                language_code=language,
                enable_automatic_punctuation=True,
                model='latest_long'
            )

            # Google is sync, run in executor
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.client.recognize(config=config, audio=audio)
            )

            if response.results:
                return response.results[0].alternatives[0].transcript
            return "No speech detected"

        except Exception as e:
            logger.error(f"❌ Google STT error: {e}")
            return f"ERROR: {str(e)}"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Google STT streaming"""
        import tempfile
        import audioop
        import wave

        combined = b''.join(audio_chunks)

        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Convert μ-law to PCM
            pcm_data = audioop.ulaw2lin(combined, 2)

            # Write proper WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(pcm_data)

            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)


class ElevenLabsSTT(BaseSTTProvider):
    """ElevenLabs Speech-to-Text - Using speech_to_text.convert() with scribe_v1 model"""

    def __init__(self):
        try:
            from elevenlabs.client import ElevenLabs
            self.ElevenLabs = ElevenLabs
        except ImportError:
            raise ImportError("elevenlabs not installed. Run: pip install elevenlabs")

        self.provider_name = 'elevenlabs_stt'
        api_key = os.getenv('ELEVENLABS_API_KEY')
        if not api_key:
            raise ValueError("ELEVENLABS_API_KEY not found")
        self.client = self.ElevenLabs(api_key=api_key)
        self.api_key = api_key
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """
        Transcribe audio file with ElevenLabs
        Uses: client.speech_to_text.convert() with scribe_v1 model
        Reference: https://elevenlabs.io/docs/api-reference/speech-to-text
        """
        try:
            from io import BytesIO

            # Map language codes to ElevenLabs format (ISO 639-2 3-letter codes)
            lang_map = {
                'en-US': 'eng',
                'en-GB': 'eng',
                'ar-SA': 'ara',
                'ar-EG': 'ara',
                'ar-AE': 'ara',
                'es-ES': 'spa',
                'es-MX': 'spa',
                'fr-FR': 'fra',
                'fr-CA': 'fra',
                'de-DE': 'deu',
                'it-IT': 'ita',
                'pt-BR': 'por',
                'pt-PT': 'por',
                'pl-PL': 'pol',
                'hi-IN': 'hin',
                'ja-JP': 'jpn',
                'ko-KR': 'kor',
                'zh-CN': 'zho',
                'ru-RU': 'rus',
                'tr-TR': 'tur',
                'nl-NL': 'nld',
                'sv-SE': 'swe',
                'da-DK': 'dan',
                'no-NO': 'nor',
                'fi-FI': 'fin',
            }

            # Get 3-letter language code (ISO 639-2)
            lang_code = lang_map.get(language, 'eng')  # Default to English

            # Read audio file into BytesIO
            with open(audio_path, 'rb') as f:
                audio_data = BytesIO(f.read())

            logger.info(f"📡 Using ElevenLabs speech_to_text.convert() with scribe_v1...")

            # Call ElevenLabs STT API
            transcription = self.client.speech_to_text.convert(
                file=audio_data,
                model_id="scribe_v1",
                language_code=lang_code,  # or None for auto-detect
                tag_audio_events=False,  # Don't need events for basic transcription
                diarize=False  # Don't need speaker identification
            )

            # Extract text from response
            if hasattr(transcription, 'text'):
                return transcription.text
            elif isinstance(transcription, dict) and 'text' in transcription:
                return transcription['text']
            elif hasattr(transcription, 'transcript'):
                return transcription.transcript
            else:
                # Return string representation if structure is different
                logger.warning(f"Unexpected response format: {type(transcription)}")
                return str(transcription)

        except Exception as e:
            logger.error(f"❌ ElevenLabs STT error: {e}")
            logger.info("💡 Make sure:")
            logger.info("   1. You have ElevenLabs API access")
            logger.info("   2. Your plan includes Speech-to-Text")
            logger.info("   3. pip install elevenlabs is up to date")
            return f"ERROR: {str(e)}"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """ElevenLabs streaming transcription"""
        import tempfile
        import audioop
        import wave

        # Combine chunks into single audio
        combined_audio = b''.join(audio_chunks)

        # Write to temp file with proper WAV format
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Convert μ-law to PCM
            pcm_data = audioop.ulaw2lin(combined_audio, 2)

            # Write proper WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(pcm_data)

            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)

    async def detect_language(self, audio_path: str) -> str:
        """
        Detect language using ElevenLabs
        Set language_code=None for auto-detection
        """
        try:
            from io import BytesIO

            logger.info("🌍 Using ElevenLabs auto-detect (language_code=None)...")

            # Read audio file
            with open(audio_path, 'rb') as f:
                audio_data = BytesIO(f.read())

            # Call with language_code=None for auto-detection
            transcription = self.client.speech_to_text.convert(
                file=audio_data,
                model_id="scribe_v1",
                language_code=None,  # Auto-detect
                tag_audio_events=False,
                diarize=False
            )

            # Try to extract detected language from response
            if hasattr(transcription, 'language'):
                detected = transcription.language
            elif isinstance(transcription, dict) and 'language' in transcription:
                detected = transcription['language']
            else:
                # If language not in response, return default
                logger.info("⚠️  Language not in response, returning default")
                detected = 'eng'

            # Map back to standard format
            reverse_map = {
                'eng': 'en-US',
                'ara': 'ar-SA',
                'spa': 'es-ES',
                'fra': 'fr-FR',
                'deu': 'de-DE',
                'ita': 'it-IT',
                'por': 'pt-BR',
                'pol': 'pl-PL',
                'hin': 'hi-IN',
                'jpn': 'ja-JP',
                'kor': 'ko-KR',
                'zho': 'zh-CN',
                'rus': 'ru-RU',
                'tur': 'tr-TR',
            }

            return reverse_map.get(detected, 'en-US')

        except Exception as e:
            logger.error(f"❌ ElevenLabs language detection error: {e}")
            return "en-US"


class GeminiSTT(BaseSTTProvider):
    """Google Gemini 2.5 Flash with Audio Understanding (supports Arabic and language detection)"""

    def __init__(self):
        try:
            import google.generativeai as genai
            self.genai = genai
        except ImportError:
            raise ImportError("google-generativeai not installed. Run: pip install google-generativeai")

        self.provider_name = 'gemini_2.5_flash'
        # Try GOOGLE_API_KEY first, fall back to GEMINI_API_KEY for backwards compatibility
        api_key = os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')
        if not api_key:
            raise ValueError("GOOGLE_API_KEY not found (or GEMINI_API_KEY)")

        self.genai.configure(api_key=api_key)
        self.model = self.genai.GenerativeModel(
            os.getenv('GEMINI_MODEL', 'gemini-2.0-flash-exp')
        )
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with Gemini (supports Arabic)"""
        try:
            # Upload audio file to Gemini
            audio_file = self.genai.upload_file(audio_path)

            # Wait for processing
            import time
            while audio_file.state.name == "PROCESSING":
                await asyncio.sleep(0.5)
                audio_file = self.genai.get_file(audio_file.name)

            if audio_file.state.name == "FAILED":
                raise ValueError("Audio file processing failed")

            # Create language-aware prompt
            lang_map = {
                'ar-SA': 'Arabic',
                'ar-EG': 'Arabic',
                'ar-AE': 'Arabic',
                'en-US': 'English',
                'en-GB': 'English',
                'es-ES': 'Spanish',
                'fr-FR': 'French',
                'de-DE': 'German',
            }

            lang_code = language.split('-')[0]
            lang_name = lang_map.get(language, 'English')

            if lang_code == 'ar':
                # Special prompt for Arabic (supports right-to-left)
                prompt = """استمع إلى الصوت واكتب بالضبط ما قيل.
                أضف علامات الترقيم والحروف الكبيرة المناسبة.
                اكتب النص المنسوخ فقط، ولا شيء آخر."""
            else:
                prompt = f"""Please transcribe the audio exactly as spoken in {lang_name}. 
                Include punctuation and proper capitalization. 
                Only output the transcribed text, nothing else."""

            # Generate transcription
            response = await asyncio.to_thread(
                self.model.generate_content,
                [prompt, audio_file]
            )

            # Clean up uploaded file
            self.genai.delete_file(audio_file.name)

            return response.text.strip()

        except Exception as e:
            logger.error(f"❌ Gemini STT error: {e}")
            return f"ERROR: {str(e)}"

    async def detect_language(self, audio_path: str) -> str:
        """
        Detect language using Gemini's multimodal understanding
        Gemini can detect languages including Arabic!
        """
        try:
            # Upload audio file
            audio_file = self.genai.upload_file(audio_path)

            # Wait for processing
            while audio_file.state.name == "PROCESSING":
                await asyncio.sleep(0.5)
                audio_file = self.genai.get_file(audio_file.name)

            if audio_file.state.name == "FAILED":
                raise ValueError("Audio file processing failed")

            # Ask Gemini to detect the language
            prompt = """Listen to this audio and identify the language being spoken.
            Respond with ONLY the ISO language code (e.g., 'en-US', 'ar-SA', 'es-ES', 'fr-FR').
            If you detect Arabic, specify the dialect if possible (ar-SA for Saudi, ar-EG for Egyptian).
            Just the code, nothing else."""

            response = await asyncio.to_thread(
                self.model.generate_content,
                [prompt, audio_file]
            )

            # Clean up
            self.genai.delete_file(audio_file.name)

            # Extract language code
            detected = response.text.strip()

            # Validate format
            if '-' in detected and len(detected) <= 6:
                logger.info(f"🌍 Gemini detected language: {detected}")
                return detected

            # Fallback mapping
            lang_fallback = {
                'english': 'en-US',
                'arabic': 'ar-SA',
                'spanish': 'es-ES',
                'french': 'fr-FR',
                'german': 'de-DE',
            }

            return lang_fallback.get(detected.lower(), 'en-US')

        except Exception as e:
            logger.error(f"❌ Gemini language detection error: {e}")
            return "en-US"

    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Gemini streaming transcription - combine chunks and transcribe"""
        import tempfile
        import audioop
        import wave

        # Combine chunks into single audio
        combined_audio = b''.join(audio_chunks)

        # Write to temp file with proper WAV format
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Convert μ-law to PCM
            pcm_data = audioop.ulaw2lin(combined_audio, 2)

            # Write proper WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(pcm_data)

            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)


# ============================================================================
# Audio Processing Utils
# ============================================================================

def simulate_twilio_chunks(wav_file: str, chunk_duration_ms: int = 20) -> List[bytes]:
    """
    Simulate Twilio Media Stream chunks
    Twilio sends audio in μ-law format, 20ms chunks, 8kHz sample rate

    Args:
        wav_file: Path to WAV file
        chunk_duration_ms: Duration of each chunk in milliseconds (Twilio uses 20ms)

    Returns:
        List of audio chunks in μ-law format (as Twilio sends them)
    """
    logger.info(f"📦 Simulating Twilio chunks from: {wav_file}")

    with wave.open(wav_file, 'rb') as wf:
        # Get WAV properties
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()

        logger.info(f"  Original: {framerate}Hz, {channels}ch, {sample_width*8}bit")

        # Read all audio data
        audio_data = wf.readframes(n_frames)

        # Convert to mono if stereo
        if channels == 2:
            audio_data = audioop.tomono(audio_data, sample_width, 0.5, 0.5)

        # Resample to 8kHz (Twilio's rate)
        if framerate != 8000:
            audio_data, _ = audioop.ratecv(
                audio_data,
                sample_width,
                1,  # mono
                framerate,
                8000,  # target rate
                None
            )
            framerate = 8000

        # Convert to μ-law (Twilio format)
        ulaw_data = audioop.lin2ulaw(audio_data, sample_width)

        logger.info(f"  Twilio format: 8000Hz, 1ch, μ-law")

        # Split into chunks
        # 20ms of audio at 8kHz = 160 samples
        chunk_size = int(8000 * chunk_duration_ms / 1000)

        chunks = []
        for i in range(0, len(ulaw_data), chunk_size):
            chunk = ulaw_data[i:i + chunk_size]
            chunks.append(chunk)

        logger.info(f"  Created {len(chunks)} chunks of {chunk_duration_ms}ms each")

        return chunks


def convert_chunks_to_wav(chunks: List[bytes], output_path: str):
    """
    Convert μ-law chunks back to WAV file
    Useful for debugging
    """
    # Combine chunks
    ulaw_data = b''.join(chunks)

    # Convert μ-law to linear PCM
    pcm_data = audioop.ulaw2lin(ulaw_data, 2)  # 2 bytes per sample (16-bit)

    # Write WAV file
    with wave.open(output_path, 'wb') as wf:
        wf.setnchannels(1)  # mono
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(8000)  # 8kHz
        wf.writeframes(pcm_data)

    logger.info(f"💾 Saved reconstructed audio to: {output_path}")


# ============================================================================
# Testing Functions
# ============================================================================

async def test_provider_file(provider: BaseSTTProvider, audio_file: str, language: str = 'en-US'):
    """Test provider with complete audio file"""
    logger.info(f"\n{'='*80}")
    logger.info(f"🧪 Testing {provider.provider_name} - File Mode")
    logger.info(f"{'='*80}")

    start_time = time.time()

    try:
        transcript = await provider.transcribe_file(audio_file, language)

        elapsed = time.time() - start_time

        logger.info(f"✅ Success!")
        logger.info(f"⏱️  Time: {elapsed:.2f}s")
        logger.info(f"📝 Transcript: {transcript}")

        return {
            'provider': provider.provider_name,
            'mode': 'file',
            'success': True,
            'time': elapsed,
            'transcript': transcript,
            'error': None
        }

    except Exception as e:
        elapsed = time.time() - start_time
        logger.error(f"❌ Failed: {str(e)}")

        return {
            'provider': provider.provider_name,
            'mode': 'file',
            'success': False,
            'time': elapsed,
            'transcript': None,
            'error': str(e)
        }


async def test_provider_stream(provider: BaseSTTProvider, audio_file: str, language: str = 'en-US'):
    """Test provider with chunked/streaming audio"""
    logger.info(f"\n{'='*80}")
    logger.info(f"🧪 Testing {provider.provider_name} - Stream Mode (Simulated Twilio)")
    logger.info(f"{'='*80}")

    # Simulate Twilio chunks
    chunks = simulate_twilio_chunks(audio_file, chunk_duration_ms=20)

    start_time = time.time()

    try:
        transcript = await provider.transcribe_stream(chunks, language)

        elapsed = time.time() - start_time

        logger.info(f"✅ Success!")
        logger.info(f"⏱️  Time: {elapsed:.2f}s")
        logger.info(f"📦 Processed {len(chunks)} chunks")
        logger.info(f"📝 Transcript: {transcript}")

        return {
            'provider': provider.provider_name,
            'mode': 'stream',
            'success': True,
            'time': elapsed,
            'chunks': len(chunks),
            'transcript': transcript,
            'error': None
        }

    except Exception as e:
        elapsed = time.time() - start_time
        logger.error(f"❌ Failed: {str(e)}")

        return {
            'provider': provider.provider_name,
            'mode': 'stream',
            'success': False,
            'time': elapsed,
            'chunks': len(chunks),
            'transcript': None,
            'error': str(e)
        }


async def test_language_detection(provider: BaseSTTProvider, audio_file: str):
    """Test language detection capability"""
    logger.info(f"\n{'='*80}")
    logger.info(f"🌍 Testing {provider.provider_name} - Language Detection")
    logger.info(f"{'='*80}")

    start_time = time.time()

    try:
        detected_language = await provider.detect_language(audio_file)

        elapsed = time.time() - start_time

        logger.info(f"✅ Success!")
        logger.info(f"⏱️  Time: {elapsed:.2f}s")
        logger.info(f"🌍 Detected Language: {detected_language}")

        return {
            'provider': provider.provider_name,
            'mode': 'language_detection',
            'success': True,
            'time': elapsed,
            'detected_language': detected_language,
            'error': None
        }

    except NotImplementedError:
        logger.info(f"⚠️  Language detection not supported by {provider.provider_name}")
        return {
            'provider': provider.provider_name,
            'mode': 'language_detection',
            'success': False,
            'time': 0,
            'detected_language': None,
            'error': 'Not supported'
        }
    except Exception as e:
        elapsed = time.time() - start_time
        logger.error(f"❌ Failed: {str(e)}")

        return {
            'provider': provider.provider_name,
            'mode': 'language_detection',
            'success': False,
            'time': elapsed,
            'detected_language': None,
            'error': str(e)
        }


async def test_all_providers(audio_file: str, language: str = 'en-US'):
    """Test all available providers"""

    providers = []

    # Try to initialize each provider
    for provider_class in [OpenAIWhisperSTT, DeepgramSTT, AssemblyAISTT, GoogleSTT, ElevenLabsSTT, GeminiSTT]:
        try:
            provider = provider_class()
            providers.append(provider)
        except Exception as e:
            logger.warning(f"⚠️ Skipping {provider_class.__name__}: {e}")

    if not providers:
        logger.error("❌ No providers available!")
        return

    logger.info(f"\n{'='*80}")
    logger.info(f"🎯 Testing {len(providers)} providers with: {audio_file}")
    logger.info(f"{'='*80}\n")

    results = []

    # Test file mode
    for provider in providers:
        result = await test_provider_file(provider, audio_file, language)
        results.append(result)
        await asyncio.sleep(1)  # Rate limiting

    # Test stream mode
    for provider in providers:
        result = await test_provider_stream(provider, audio_file, language)
        results.append(result)
        await asyncio.sleep(1)  # Rate limiting

    # Print summary
    print_test_summary(results)

    return results


def print_test_summary(results: List[Dict]):
    """Print formatted test results summary"""
    logger.info(f"\n{'='*80}")
    logger.info(f"📊 TEST SUMMARY")
    logger.info(f"{'='*80}\n")

    # Group by provider
    by_provider = {}
    for result in results:
        provider = result['provider']
        if provider not in by_provider:
            by_provider[provider] = []
        by_provider[provider].append(result)

    # Print results
    for provider, provider_results in by_provider.items():
        logger.info(f"🔷 {provider.upper()}")

        for result in provider_results:
            mode = result['mode']
            success = "✅" if result['success'] else "❌"
            time_str = f"{result['time']:.2f}s" if result['time'] else "N/A"

            logger.info(f"  {mode:10} {success} {time_str:>8}")

            if result['success'] and result['transcript']:
                transcript_preview = result['transcript'][:80]
                if len(result['transcript']) > 80:
                    transcript_preview += "..."
                logger.info(f"    → {transcript_preview}")
            elif not result['success']:
                logger.info(f"    → Error: {result['error']}")

        logger.info("")


# ============================================================================
# Main CLI
# ============================================================================

async def main():
    import argparse

    parser = argparse.ArgumentParser(description='Test STT providers')
    parser.add_argument('--provider',
                       choices=['all', 'openai_whisper', 'deepgram', 'assemblyai', 'google_stt', 'elevenlabs_stt', 'gemini_2.5_flash'],
                       default='all',
                       help='STT provider to test')
    parser.add_argument('--file',
                       default='test_audio.wav',
                       help='Audio file to test (WAV format)')
    parser.add_argument('--language',
                       default='en-US',
                       help='Language code')
    parser.add_argument('--mode',
                       choices=['file', 'stream', 'detect', 'both', 'all'],
                       default='both',
                       help='Test mode: file, stream, detect (language), both (file+stream), or all (file+stream+detect)')
    parser.add_argument('--create-sample',
                       action='store_true',
                       help='Create sample audio file for testing')
    parser.add_argument('--create-arabic-sample',
                       action='store_true',
                       help='Create Arabic sample audio file for testing')

    args = parser.parse_args()

    # Create sample audio if requested
    if args.create_sample:
        create_sample_audio(args.file)
        logger.info(f"✅ Created sample audio: {args.file}")
        return

    if args.create_arabic_sample:
        create_arabic_sample_audio(args.file)
        logger.info(f"✅ Created Arabic sample audio: {args.file}")
        return

    # Check if file exists
    if not os.path.exists(args.file):
        logger.error(f"❌ Audio file not found: {args.file}")
        logger.info("💡 Use --create-sample to create an English test file")
        logger.info("💡 Use --create-arabic-sample to create an Arabic test file")
        return

    # Test all providers
    if args.provider == 'all':
        await test_all_providers(args.file, args.language)
    else:
        # Test single provider
        provider_map = {
            'openai_whisper': OpenAIWhisperSTT,
            'deepgram': DeepgramSTT,
            'assemblyai': AssemblyAISTT,
            'google_stt': GoogleSTT,
            'elevenlabs_stt': ElevenLabsSTT,
            'gemini_2.5_flash': GeminiSTT
        }

        try:
            provider = provider_map[args.provider]()

            if args.mode in ['file', 'both', 'all']:
                await test_provider_file(provider, args.file, args.language)

            if args.mode in ['stream', 'both', 'all']:
                await test_provider_stream(provider, args.file, args.language)

            if args.mode in ['detect', 'all']:
                await test_language_detection(provider, args.file)

        except Exception as e:
            logger.error(f"❌ Failed to initialize {args.provider}: {e}")


def create_sample_audio(output_file: str):
    """Create a sample WAV file for testing"""
    import numpy as np

    # Generate 3 seconds of audio with a simple tone
    sample_rate = 16000
    duration = 3
    frequency = 440  # A4 note

    t = np.linspace(0, duration, int(sample_rate * duration))
    audio = np.sin(2 * np.pi * frequency * t)

    # Convert to 16-bit PCM
    audio = (audio * 32767).astype(np.int16)

    # Write WAV file
    with wave.open(output_file, 'wb') as wf:
        wf.setnchannels(1)  # mono
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(audio.tobytes())

    logger.info(f"✅ Created English sample audio: {output_file}")
    logger.info(f"   Duration: {duration}s, Sample rate: {sample_rate}Hz")
    logger.info(f"   Note: This is a test tone. For real testing, record actual speech.")


def create_arabic_sample_audio(output_file: str):
    """
    Create a sample Arabic audio file for testing
    Note: This creates a placeholder. For real testing, you should:
    1. Record actual Arabic speech, OR
    2. Use a TTS service to generate Arabic audio
    """
    try:
        # Try using gTTS (Google Text-to-Speech) for Arabic
        from gtts import gTTS

        # Arabic test phrase: "Hello, I would like to order food"
        arabic_text = "مرحبا، أريد أن أطلب طعام"

        tts = gTTS(text=arabic_text, lang='ar', slow=False)

        # Save as MP3 first
        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            temp_mp3 = f.name

        tts.save(temp_mp3)

        # Convert MP3 to WAV using pydub
        try:
            from pydub import AudioSegment

            audio = AudioSegment.from_mp3(temp_mp3)
            audio = audio.set_frame_rate(16000).set_channels(1)
            audio.export(output_file, format='wav')

            os.unlink(temp_mp3)

            logger.info(f"✅ Created Arabic sample audio: {output_file}")
            logger.info(f"   Text: {arabic_text}")
            logger.info(f"   Translation: 'Hello, I would like to order food'")

        except ImportError:
            logger.error("❌ pydub not installed. Install: pip install pydub")
            logger.error("❌ Also requires ffmpeg. Install: brew install ffmpeg (Mac) or apt-get install ffmpeg (Linux)")
            os.unlink(temp_mp3)

    except ImportError:
        logger.error("❌ gTTS not installed. Install: pip install gtts")
        logger.info("💡 Alternative: Record Arabic speech manually")
        logger.info("💡 Or use online TTS services to generate Arabic audio")

        # Fallback: create tone
        create_sample_audio(output_file)
        logger.warning("⚠️  Created test tone instead. Replace with real Arabic audio for accurate testing.")


if __name__ == '__main__':
    asyncio.run(main())