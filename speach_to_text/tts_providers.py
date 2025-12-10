"""
TTS Providers Module
Text-to-Speech providers for real-time voice synthesis
"""

import os
import asyncio
import logging
from typing import Optional, Union
from pathlib import Path
from io import BytesIO

logger = logging.getLogger(__name__)


class BaseTTSProvider:
    """Base class for all TTS providers"""

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """
        Synthesize text to speech

        Args:
            text: Text to convert to speech
            output_path: Optional path to save audio file
            voice: Voice ID/name to use
            language: Language code

        Returns:
            Audio bytes if no output_path, otherwise path to saved file
        """
        raise NotImplementedError

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available voices for this provider"""
        raise NotImplementedError


class OpenAITTS(BaseTTSProvider):
    """OpenAI TTS - High quality, natural voices"""

    def __init__(self):
        try:
            from openai import AsyncOpenAI
            self.AsyncOpenAI = AsyncOpenAI
        except ImportError:
            raise ImportError("openai not installed. Run: pip install openai")

        self.provider_name = 'openai_tts'
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found")

        self.client = self.AsyncOpenAI(api_key=api_key)
        self.model = os.getenv('OPENAI_TTS_MODEL', 'tts-1')  # tts-1 or tts-1-hd
        logger.info(f"✅ Initialized {self.provider_name}")

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """
        Synthesize with OpenAI TTS

        Available voices: alloy, echo, fable, onyx, nova, shimmer
        """
        if not voice:
            voice = os.getenv('OPENAI_TTS_VOICE', 'alloy')

        try:
            response = await self.client.audio.speech.create(
                model=self.model,
                voice=voice,
                input=text
            )

            # Get audio bytes
            audio_bytes = response.content

            if output_path:
                # Save to file
                with open(output_path, 'wb') as f:
                    f.write(audio_bytes)
                return output_path
            else:
                return audio_bytes

        except Exception as e:
            logger.error(f"❌ OpenAI TTS error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available OpenAI voices"""
        return [
            {'id': 'alloy', 'name': 'Alloy', 'gender': 'neutral'},
            {'id': 'echo', 'name': 'Echo', 'gender': 'male'},
            {'id': 'fable', 'name': 'Fable', 'gender': 'neutral'},
            {'id': 'onyx', 'name': 'Onyx', 'gender': 'male'},
            {'id': 'nova', 'name': 'Nova', 'gender': 'female'},
            {'id': 'shimmer', 'name': 'Shimmer', 'gender': 'female'}
        ]


class ElevenLabsTTS(BaseTTSProvider):
    """ElevenLabs TTS - Most natural, multilingual"""

    def __init__(self):
        try:
            from elevenlabs.client import ElevenLabs
            self.ElevenLabs = ElevenLabs
        except ImportError:
            raise ImportError("elevenlabs not installed. Run: pip install elevenlabs")

        self.provider_name = 'elevenlabs_tts'
        api_key = os.getenv('ELEVENLABS_API_KEY')
        if not api_key:
            raise ValueError("ELEVENLABS_API_KEY not found")

        self.client = self.ElevenLabs(api_key=api_key)
        self.model = os.getenv('ELEVENLABS_MODEL', 'eleven_multilingual_v2')
        logger.info(f"✅ Initialized {self.provider_name}")

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """
        Synthesize with ElevenLabs

        Supports multiple languages including Arabic
        """
        if not voice:
            # Default voices
            voice_map = {
                'ar': '21m00Tcm4TlvDq8ikWAM',  # Rachel (multilingual)
                'en': '21m00Tcm4TlvDq8ikWAM',  # Rachel
            }
            lang_code = language.split('-')[0]
            voice = os.getenv('ELEVENLABS_VOICE', voice_map.get(lang_code, '21m00Tcm4TlvDq8ikWAM'))

        try:
            # Generate speech using text_to_speech.convert
            audio_generator = self.client.text_to_speech.convert(
                voice_id=voice,
                text=text,
                model_id=self.model
            )

            # Convert generator to bytes
            audio_bytes = b''.join(audio_generator)

            if output_path:
                # Save to file
                with open(output_path, 'wb') as f:
                    f.write(audio_bytes)
                return output_path
            else:
                return audio_bytes

        except Exception as e:
            logger.error(f"❌ ElevenLabs TTS error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available ElevenLabs voices"""
        try:
            voices = self.client.voices.get_all()
            return [
                {
                    'id': voice.voice_id,
                    'name': voice.name,
                    'language': getattr(voice, 'labels', {}).get('language', 'multi')
                }
                for voice in voices.voices
            ]
        except Exception as e:
            logger.error(f"❌ Error fetching voices: {e}")
            # Return default voices
            return [
                {'id': '21m00Tcm4TlvDq8ikWAM', 'name': 'Rachel', 'language': 'multi'},
                {'id': 'AZnzlk1XvdvUeBnXmlld', 'name': 'Domi', 'language': 'multi'},
                {'id': 'EXAVITQu4vr4xnSDxMaL', 'name': 'Bella', 'language': 'multi'},
            ]


class GoogleTTS(BaseTTSProvider):
    """Google Text-to-Speech - Wide language support"""

    def __init__(self):
        try:
            from google.cloud import texttospeech
            self.texttospeech = texttospeech
        except ImportError:
            raise ImportError("google-cloud-texttospeech not installed. Run: pip install google-cloud-texttospeech")

        self.provider_name = 'google_tts'

        # Google Cloud credentials
        credentials_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        if not credentials_path:
            raise ValueError(
                "GOOGLE_APPLICATION_CREDENTIALS not found. "
                "This provider requires Google Cloud credentials. "
                "Either set GOOGLE_APPLICATION_CREDENTIALS or use a different TTS_ENGINE "
                "(e.g., TTS_ENGINE=elevenlabs)"
            )

        if not os.path.exists(credentials_path):
            raise ValueError(
                f"GOOGLE_APPLICATION_CREDENTIALS file not found: {credentials_path}. "
                "Please provide a valid path to your Google Cloud credentials JSON file, "
                "or use a different TTS_ENGINE (e.g., TTS_ENGINE=elevenlabs)"
            )

        try:
            self.client = self.texttospeech.TextToSpeechClient()
            logger.info(f"✅ Initialized {self.provider_name}")
        except Exception as e:
            raise ValueError(
                f"Failed to initialize Google Cloud TTS client: {e}. "
                "Please check your GOOGLE_APPLICATION_CREDENTIALS file, "
                "or use a different TTS_ENGINE (e.g., TTS_ENGINE=elevenlabs)"
            )

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """Synthesize with Google Cloud TTS"""

        # Set voice
        if not voice:
            # Auto-select voice based on language
            voice_map = {
                'ar-SA': 'ar-XA-Wavenet-A',
                'en-US': 'en-US-Wavenet-D',
                'es-ES': 'es-ES-Wavenet-B',
                'fr-FR': 'fr-FR-Wavenet-A',
            }
            voice = voice_map.get(language, 'en-US-Wavenet-D')

        try:
            # Prepare request
            synthesis_input = self.texttospeech.SynthesisInput(text=text)

            voice_params = self.texttospeech.VoiceSelectionParams(
                language_code=language,
                name=voice
            )

            audio_config = self.texttospeech.AudioConfig(
                audio_encoding=self.texttospeech.AudioEncoding.MP3
            )

            # Synthesize (blocking call, wrap in executor)
            response = await asyncio.to_thread(
                self.client.synthesize_speech,
                input=synthesis_input,
                voice=voice_params,
                audio_config=audio_config
            )

            audio_bytes = response.audio_content

            if output_path:
                with open(output_path, 'wb') as f:
                    f.write(audio_bytes)
                return output_path
            else:
                return audio_bytes

        except Exception as e:
            logger.error(f"❌ Google TTS error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available Google voices"""
        try:
            response = await asyncio.to_thread(self.client.list_voices, language_code=language)
            return [
                {
                    'id': voice.name,
                    'name': voice.name,
                    'language': voice.language_codes[0] if voice.language_codes else 'unknown'
                }
                for voice in response.voices
            ]
        except Exception as e:
            logger.error(f"❌ Error fetching voices: {e}")
            return []


class AmazonPollyTTS(BaseTTSProvider):
    """Amazon Polly TTS - AWS integration"""

    def __init__(self):
        try:
            import boto3
            self.boto3 = boto3
        except ImportError:
            raise ImportError("boto3 not installed. Run: pip install boto3")

        self.provider_name = 'amazon_polly'

        # AWS credentials
        aws_region = os.getenv('AWS_REGION', 'us-east-1')

        self.client = self.boto3.client(
            'polly',
            region_name=aws_region
        )

        logger.info(f"✅ Initialized {self.provider_name}")

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """Synthesize with Amazon Polly"""

        if not voice:
            # Default voices by language
            voice_map = {
                'ar-SA': 'Zeina',
                'en-US': 'Joanna',
                'es-ES': 'Lucia',
                'fr-FR': 'Celine',
            }
            voice = voice_map.get(language, 'Joanna')

        try:
            # Synthesize
            response = await asyncio.to_thread(
                self.client.synthesize_speech,
                Text=text,
                OutputFormat='mp3',
                VoiceId=voice
            )

            # Read audio stream
            audio_bytes = response['AudioStream'].read()

            if output_path:
                with open(output_path, 'wb') as f:
                    f.write(audio_bytes)
                return output_path
            else:
                return audio_bytes

        except Exception as e:
            logger.error(f"❌ Amazon Polly error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available Polly voices"""
        try:
            params = {}
            if language:
                params['LanguageCode'] = language

            response = await asyncio.to_thread(
                self.client.describe_voices,
                **params
            )

            return [
                {
                    'id': voice['Id'],
                    'name': voice['Name'],
                    'language': voice['LanguageCode'],
                    'gender': voice['Gender']
                }
                for voice in response['Voices']
            ]
        except Exception as e:
            logger.error(f"❌ Error fetching voices: {e}")
            return []


class DeepgramTTS(BaseTTSProvider):
    """Deepgram TTS - Fast and natural"""

    def __init__(self):
        try:
            from deepgram import DeepgramClient
            self.DeepgramClient = DeepgramClient
        except ImportError:
            raise ImportError("deepgram-sdk not installed. Run: pip install deepgram-sdk")

        self.provider_name = 'deepgram_tts'
        api_key = os.getenv('DEEPGRAM_API_KEY')
        if not api_key:
            raise ValueError("DEEPGRAM_API_KEY not found")

        self.client = self.DeepgramClient(api_key)
        logger.info(f"✅ Initialized {self.provider_name}")

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """Synthesize with Deepgram TTS"""

        if not voice:
            voice = os.getenv('DEEPGRAM_TTS_VOICE', 'aura-asteria-en')

        try:
            # Prepare options
            options = {
                'text': text,
                'model': voice
            }

            # Generate speech
            response = self.client.speak.v('1').save(
                output_path if output_path else 'temp_audio.mp3',
                options
            )

            if output_path:
                return output_path
            else:
                # Read temp file and return bytes
                with open('temp_audio.mp3', 'rb') as f:
                    audio_bytes = f.read()
                os.remove('temp_audio.mp3')
                return audio_bytes

        except Exception as e:
            logger.error(f"❌ Deepgram TTS error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """Get available Deepgram voices"""
        # Deepgram Aura voices
        voices = [
            {'id': 'aura-asteria-en', 'name': 'Asteria', 'language': 'en'},
            {'id': 'aura-luna-en', 'name': 'Luna', 'language': 'en'},
            {'id': 'aura-stella-en', 'name': 'Stella', 'language': 'en'},
            {'id': 'aura-athena-en', 'name': 'Athena', 'language': 'en'},
            {'id': 'aura-hera-en', 'name': 'Hera', 'language': 'en'},
            {'id': 'aura-orion-en', 'name': 'Orion', 'language': 'en'},
            {'id': 'aura-arcas-en', 'name': 'Arcas', 'language': 'en'},
            {'id': 'aura-perseus-en', 'name': 'Perseus', 'language': 'en'},
            {'id': 'aura-angus-en', 'name': 'Angus', 'language': 'en'},
            {'id': 'aura-orpheus-en', 'name': 'Orpheus', 'language': 'en'},
            {'id': 'aura-helios-en', 'name': 'Helios', 'language': 'en'},
            {'id': 'aura-zeus-en', 'name': 'Zeus', 'language': 'en'},
        ]

        if language:
            lang_code = language.split('-')[0]
            return [v for v in voices if v['language'] == lang_code]
        return voices


class gTTS_Provider(BaseTTSProvider):
    """Google TTS (Free) - Simple, free, many languages"""

    def __init__(self):
        try:
            from gtts import gTTS
            self.gTTS = gTTS
        except ImportError:
            raise ImportError("gtts not installed. Run: pip install gtts")

        self.provider_name = 'gtts'
        logger.info(f"✅ Initialized {self.provider_name}")

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
        voice: Optional[str] = None,
        language: str = 'en-US'
    ) -> Union[bytes, str]:
        """Synthesize with gTTS (free)"""

        # Extract language code (en-US -> en)
        lang_code = language.split('-')[0]

        try:
            # Generate speech
            tts = self.gTTS(text=text, lang=lang_code, slow=False)

            if output_path:
                # Save to file
                await asyncio.to_thread(tts.save, output_path)
                return output_path
            else:
                # Save to BytesIO and return
                from io import BytesIO
                fp = BytesIO()
                await asyncio.to_thread(tts.write_to_fp, fp)
                fp.seek(0)
                return fp.read()

        except Exception as e:
            logger.error(f"❌ gTTS error: {e}")
            raise

    async def get_voices(self, language: Optional[str] = None) -> list:
        """gTTS doesn't have multiple voices per language"""
        return [
            {'id': 'default', 'name': 'Default', 'language': language or 'multi'}
        ]