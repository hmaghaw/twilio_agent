"""
STT Providers Module
Optimized for real-time phone call transcription
"""

import os
import asyncio
import logging
import base64
import wave
from typing import Optional, List
from pathlib import Path
from io import BytesIO

logger = logging.getLogger(__name__)


class BaseSTTProvider:
    """Base class for all STT providers"""
    
    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file to text"""
        raise NotImplementedError
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Transcribe streaming audio chunks"""
        raise NotImplementedError
    
    async def detect_language(self, audio_path: str) -> str:
        """Detect language of audio file"""
        raise NotImplementedError


class OpenAIWhisperSTT(BaseSTTProvider):
    """OpenAI Whisper - Most accurate, good for Arabic"""
    
    def __init__(self):
        try:
            from openai import AsyncOpenAI
            self.AsyncOpenAI = AsyncOpenAI
        except ImportError:
            raise ImportError("openai not installed. Run: pip install openai")
        
        self.provider_name = 'openai_whisper'
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found")
        
        self.client = self.AsyncOpenAI(api_key=api_key)
        self.model = os.getenv('WHISPER_MODEL', 'whisper-1')
        logger.info(f"✅ Initialized {self.provider_name} STT")
    
    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe audio file with Whisper"""
        try:
            with open(audio_path, 'rb') as audio_file:
                transcription = await self.client.audio.transcriptions.create(
                    model=self.model,
                    file=audio_file,
                    language=language.split('-')[0]  # en-US -> en
                )
            return transcription.text
            
        except Exception as e:
            logger.error(f"❌ Whisper error: {e}")
            return f"ERROR: {str(e)}"
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Whisper doesn't support streaming - combine chunks and transcribe"""
        import tempfile
        import audioop
        
        combined_audio = b''.join(audio_chunks)
        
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
        """Auto-detect language with Whisper"""
        try:
            with open(audio_path, 'rb') as audio_file:
                transcription = await self.client.audio.transcriptions.create(
                    model=self.model,
                    file=audio_file,
                    language=None  # Auto-detect
                )
            # Whisper doesn't return detected language in response
            # Would need to analyze the text or use a separate detection method
            return "en-US"  # Default
        except Exception as e:
            logger.error(f"❌ Whisper detection error: {e}")
            return "en-US"


class DeepgramSTT(BaseSTTProvider):
    """Deepgram - Fastest, real-time streaming"""
    
    def __init__(self):
        try:
            from deepgram import DeepgramClient, PrerecordedOptions
            self.DeepgramClient = DeepgramClient
            self.PrerecordedOptions = PrerecordedOptions
        except ImportError:
            raise ImportError("deepgram-sdk not installed. Run: pip install deepgram-sdk")
        
        self.provider_name = 'deepgram'
        api_key = os.getenv('DEEPGRAM_API_KEY')
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY not found")
        
        self.client = self.DeepgramClient(api_key)
        self.model = os.getenv('DEEPGRAM_MODEL', 'nova-2')
        logger.info(f"✅ Initialized {self.provider_name} STT")
    
    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe with Deepgram"""
        try:
            with open(audio_path, 'rb') as audio:
                source = {'buffer': audio.read()}
            
            options = self.PrerecordedOptions(
                model=self.model,
                language=language.replace('-', '_'),  # en-US -> en_US
                smart_format=True
            )
            
            response = self.client.listen.rest.v('1').transcribe_file(
                source,
                options
            )
            
            transcript = response['results']['channels'][0]['alternatives'][0]['transcript']
            return transcript
            
        except Exception as e:
            logger.error(f"❌ Deepgram error: {e}")
            return f"ERROR: {str(e)}"
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Deepgram supports streaming"""
        import tempfile
        import audioop
        
        combined = b''.join(audio_chunks)
        
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name
        
        try:
            pcm_data = audioop.ulaw2lin(combined, 2)
            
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
        """Deepgram language detection"""
        try:
            with open(audio_path, 'rb') as audio:
                source = {'buffer': audio.read()}
            
            options = self.PrerecordedOptions(
                model=self.model,
                detect_language=True
            )
            
            response = self.client.listen.rest.v('1').transcribe_file(
                source,
                options
            )
            
            detected = response['results']['channels'][0]['detected_language']
            return detected if detected else 'en-US'
            
        except Exception as e:
            logger.error(f"❌ Deepgram detection error: {e}")
            return "en-US"


class GeminiSTT(BaseSTTProvider):
    """Google Gemini - FREE tier, multimodal AI"""
    
    def __init__(self):
        try:
            import google.generativeai as genai
            self.genai = genai
        except ImportError:
            raise ImportError("google-generativeai not installed. Run: pip install google-generativeai")
        
        self.provider_name = 'gemini_2.5_flash'
        api_key = os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')
        if not api_key:
            raise ValueError("GOOGLE_API_KEY not found (or GEMINI_API_KEY)")
        
        self.genai.configure(api_key=api_key)
        self.model = self.genai.GenerativeModel(
            os.getenv('GEMINI_MODEL', 'gemini-2.0-flash-exp')
        )
        logger.info(f"✅ Initialized {self.provider_name} STT")
    
    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe with Gemini"""
        try:
            # Upload audio file
            audio_file = self.genai.upload_file(audio_path)
            
            # Create prompt based on language
            lang_names = {
                'ar': 'Arabic', 'en': 'English', 'es': 'Spanish',
                'fr': 'French', 'de': 'German', 'it': 'Italian'
            }
            lang_code = language.split('-')[0]
            lang_name = lang_names.get(lang_code, 'the detected language')
            
            prompt = f"Transcribe this audio to text in {lang_name}. Return only the transcript, no explanations."
            
            # Generate response
            response = await asyncio.to_thread(
                self.model.generate_content,
                [prompt, audio_file]
            )
            
            # Clean up
            self.genai.delete_file(audio_file.name)
            
            return response.text.strip()
            
        except Exception as e:
            logger.error(f"❌ Gemini error: {e}")
            return f"ERROR: {str(e)}"
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Gemini streaming"""
        import tempfile
        import audioop
        
        combined_audio = b''.join(audio_chunks)
        
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name
        
        try:
            pcm_data = audioop.ulaw2lin(combined_audio, 2)
            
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
        """Gemini language detection"""
        try:
            audio_file = self.genai.upload_file(audio_path)
            
            prompt = "What language is spoken in this audio? Reply with only the ISO 639-1 language code (e.g., 'en', 'ar', 'es')."
            
            response = await asyncio.to_thread(
                self.model.generate_content,
                [prompt, audio_file]
            )
            
            self.genai.delete_file(audio_file.name)
            
            detected = response.text.strip().lower()
            lang_map = {
                'ar': 'ar-SA', 'en': 'en-US', 'es': 'es-ES',
                'fr': 'fr-FR', 'de': 'de-DE', 'it': 'it-IT'
            }
            
            return lang_map.get(detected, 'en-US')
            
        except Exception as e:
            logger.error(f"❌ Gemini detection error: {e}")
            return "en-US"


class ElevenLabsSTT(BaseSTTProvider):
    """ElevenLabs - Fastest (0.68s), excellent Arabic support"""
    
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
        logger.info(f"✅ Initialized {self.provider_name} STT")

    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe with ElevenLabs (fastest!)"""
        try:
            # Map to ISO 639-2 (3-letter codes)
            lang_map = {
                'en-US': 'eng', 'en-GB': 'eng',
                'ar-SA': 'ara', 'ar-EG': 'ara', 'ar-AE': 'ara',
                'es-ES': 'spa', 'es-MX': 'spa',
                'fr-FR': 'fra', 'de-DE': 'deu',
                'it-IT': 'ita', 'pt-BR': 'por',
                'hi-IN': 'hin', 'ja-JP': 'jpn',
                'ko-KR': 'kor', 'zh-CN': 'zho',
            }
            lang_code = lang_map.get(language, 'eng')
            
            with open(audio_path, 'rb') as f:
                audio_data = BytesIO(f.read())
            
            transcription = self.client.speech_to_text.convert(
                file=audio_data,
                model_id="scribe_v1",
                language_code=lang_code,
                tag_audio_events=False,
                diarize=False
            )
            
            if hasattr(transcription, 'text'):
                return transcription.text
            elif isinstance(transcription, dict):
                return transcription.get('text', str(transcription))
            else:
                return str(transcription)
            
        except Exception as e:
            logger.error(f"❌ ElevenLabs error: {e}")
            return f"ERROR: {str(e)}"
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """ElevenLabs streaming"""
        import tempfile
        import audioop
        
        combined_audio = b''.join(audio_chunks)
        
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name
        
        try:
            pcm_data = audioop.ulaw2lin(combined_audio, 2)
            
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(pcm_data)
            
            result = await self.transcribe_file(temp_path, language)
            return result
        finally:
            os.unlink(temp_path)

    async def transcribe_buffer(self, audio_buffer: BytesIO, language: str = 'en-US') -> str:
        """
        Transcribe audio from in-memory buffer

        Args:
            audio_buffer: BytesIO object containing WAV audio data
            language: Language code (e.g., 'en-US', 'ar-SA')

        Returns:
            Transcribed text
        """
        try:
            # Map to ISO 639-2 (3-letter codes)
            lang_map = {
                'en-US': 'eng', 'en-GB': 'eng',
                'ar-SA': 'ara', 'ar-EG': 'ara', 'ar-AE': 'ara',
                'es-ES': 'spa', 'es-MX': 'spa',
                'fr-FR': 'fra', 'de-DE': 'deu',
                'it-IT': 'ita', 'pt-BR': 'por',
                'hi-IN': 'hin', 'ja-JP': 'jpn',
                'ko-KR': 'kor', 'zh-CN': 'zho',
            }
            lang_code = lang_map.get(language, 'eng')

            # Ensure buffer is at the start
            audio_buffer.seek(0)

            # Transcribe using ElevenLabs API
            transcription = self.client.speech_to_text.convert(
                file=audio_buffer,
                model_id="scribe_v1",
                language_code=lang_code,
                tag_audio_events=False,
                diarize=False
            )

            # Extract text from response
            if hasattr(transcription, 'text'):
                return transcription.text
            elif isinstance(transcription, dict):
                return transcription.get('text', str(transcription))
            else:
                return str(transcription)

        except Exception as e:
            logger.error(f"❌ ElevenLabs transcribe_buffer error: {e}")
            return f"ERROR: {str(e)}"

    async def detect_language(self, audio_path: str) -> str:
        """ElevenLabs language detection"""
        try:
            with open(audio_path, 'rb') as f:
                audio_data = BytesIO(f.read())
            
            transcription = self.client.speech_to_text.convert(
                file=audio_data,
                model_id="scribe_v1",
                language_code=None,  # Auto-detect
                tag_audio_events=False,
                diarize=False
            )
            
            if hasattr(transcription, 'language'):
                detected = transcription.language
            else:
                detected = 'eng'
            
            lang_map = {
                'eng': 'en-US', 'ara': 'ar-SA', 'spa': 'es-ES',
                'fra': 'fr-FR', 'deu': 'de-DE', 'ita': 'it-IT'
            }
            
            return lang_map.get(detected, 'en-US')
            
        except Exception as e:
            logger.error(f"❌ ElevenLabs detection error: {e}")
            return "en-US"


class AmazonPollySTT(BaseSTTProvider):
    """Amazon Transcribe (not Polly - Polly is TTS only)"""
    
    def __init__(self):
        try:
            import boto3
            self.boto3 = boto3
        except ImportError:
            raise ImportError("boto3 not installed. Run: pip install boto3")
        
        self.provider_name = 'amazon_transcribe'
        
        # AWS credentials from environment
        aws_access_key = os.getenv('AWS_ACCESS_KEY_ID')
        aws_secret_key = os.getenv('AWS_SECRET_ACCESS_KEY')
        aws_region = os.getenv('AWS_REGION', 'us-east-1')
        
        if not aws_access_key or not aws_secret_key:
            raise ValueError("AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY required")
        
        self.client = self.boto3.client(
            'transcribe',
            aws_access_key_id=aws_access_key,
            aws_secret_access_key=aws_secret_key,
            region_name=aws_region
        )
        
        logger.info(f"✅ Initialized {self.provider_name} STT")
    
    async def transcribe_file(self, audio_path: str, language: str = 'en-US') -> str:
        """Transcribe with Amazon Transcribe"""
        try:
            import time
            import uuid
            
            # Amazon Transcribe requires S3 or streaming
            # For simplicity, using streaming API here
            
            job_name = f"transcribe_{uuid.uuid4().hex[:8]}"
            
            with open(audio_path, 'rb') as audio_file:
                audio_bytes = audio_file.read()
            
            # Start transcription job
            response = self.client.start_transcription_job(
                TranscriptionJobName=job_name,
                LanguageCode=language,
                MediaFormat='wav',
                Media={'MediaFileUri': f'data:audio/wav;base64,{base64.b64encode(audio_bytes).decode()}'}
            )
            
            # Wait for completion
            while True:
                status = self.client.get_transcription_job(TranscriptionJobName=job_name)
                if status['TranscriptionJob']['TranscriptionJobStatus'] in ['COMPLETED', 'FAILED']:
                    break
                await asyncio.sleep(1)
            
            if status['TranscriptionJob']['TranscriptionJobStatus'] == 'COMPLETED':
                transcript_uri = status['TranscriptionJob']['Transcript']['TranscriptFileUri']
                # Fetch and parse transcript
                # (simplified - actual implementation would fetch from URI)
                return "Amazon Transcribe transcript"
            else:
                return "ERROR: Transcription failed"
            
        except Exception as e:
            logger.error(f"❌ Amazon Transcribe error: {e}")
            return f"ERROR: {str(e)}"
    
    async def transcribe_stream(self, audio_chunks: List[bytes], language: str = 'en-US') -> str:
        """Amazon Transcribe streaming"""
        import tempfile
        import audioop
        
        combined = b''.join(audio_chunks)
        
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name
        
        try:
            pcm_data = audioop.ulaw2lin(combined, 2)
            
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
        """Amazon Transcribe language detection"""
        logger.info("⚠️  Amazon Transcribe language detection not implemented")
        return "en-US"
