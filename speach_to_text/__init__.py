"""
speech_to_text - A package for speech-to-text functionality with multiple providers.

This package provides a unified interface for various STT providers including:
- OpenAI Whisper
- Deepgram
- Google Gemini
- ElevenLabs
- Amazon Transcribe
"""

# Import key components to make them available at package level
from .stt_factory import STTFactory, get_stt_provider
from .stt_providers import (
    BaseSTTProvider,
    OpenAIWhisperSTT,
    DeepgramSTT,
    GeminiSTT,
    ElevenLabsSTT,
    AmazonPollySTT
)

# Define what gets imported with 'from speach_to_text import *'
__all__ = [
    'STTFactory',
    'get_stt_provider',
    'BaseSTTProvider',
    'OpenAIWhisperSTT',
    'DeepgramSTT',
    'GeminiSTT',
    'ElevenLabsSTT',
    'AmazonPollySTT'
]

# Set package version
__version__ = '0.1.0'