"""
STT Factory
Selects STT provider based on STT_ENGINE environment variable
Optimized for real-time phone call transcription
"""

import os
import logging
from typing import Optional
from dotenv import load_dotenv
from speach_to_text.stt_providers import (
    BaseSTTProvider,
    OpenAIWhisperSTT,
    DeepgramSTT,
    GeminiSTT,
    ElevenLabsSTT,
    AmazonPollySTT
)

# Load environment variables from .env file
load_dotenv()

logger = logging.getLogger(__name__)


class STTFactory:
    """Factory for creating STT provider instances"""
    
    PROVIDERS = {
        'openai_whisper': OpenAIWhisperSTT,
        'whisper': OpenAIWhisperSTT,  # Alias
        'deepgram': DeepgramSTT,
        'gemini': GeminiSTT,
        'gemini_2.5_flash': GeminiSTT,  # Alias
        'elevenlabs': ElevenLabsSTT,
        'elevenlabs_stt': ElevenLabsSTT,  # Alias
        'amazon_transcribe': AmazonPollySTT,
        'aws_transcribe': AmazonPollySTT,  # Alias
    }
    
    @classmethod
    def create(cls, engine: Optional[str] = None) -> BaseSTTProvider:
        """
        Create STT provider based on engine name
        
        Args:
            engine: Provider name (defaults to STT_ENGINE env var)
        
        Returns:
            STT provider instance
        
        Raises:
            ValueError: If engine not found or not configured
        
        Examples:
            # Using environment variable
            export STT_ENGINE=elevenlabs
            stt = STTFactory.create()
            
            # Using parameter
            stt = STTFactory.create('openai_whisper')
        """
        # Get engine from parameter or environment
        if engine is None:
            engine = os.getenv('STT_ENGINE', 'elevenlabs')  # Default to fastest
        
        engine = engine.lower().strip()
        
        # Get provider class
        provider_class = cls.PROVIDERS.get(engine)
        
        if not provider_class:
            available = ', '.join(cls.PROVIDERS.keys())
            raise ValueError(
                f"Unknown STT engine: '{engine}'. "
                f"Available: {available}"
            )
        
        # Try to create instance
        try:
            provider = provider_class()
            logger.info(f"✅ Created STT provider: {engine}")
            return provider
            
        except Exception as e:
            logger.error(f"❌ Failed to create {engine}: {e}")
            raise
    
    @classmethod
    def list_providers(cls) -> dict:
        """List all available providers with descriptions"""
        return {
            'openai_whisper': {
                'name': 'OpenAI Whisper',
                'speed': '~1.5s',
                'accuracy': 'Highest (95%+)',
                'cost': '$0.006/min',
                'arabic': 'Excellent',
                'best_for': 'Maximum accuracy'
            },
            'deepgram': {
                'name': 'Deepgram',
                'speed': '~0.9s',
                'accuracy': 'High (94%+)',
                'cost': '$0.008/min',
                'arabic': 'Excellent',
                'best_for': 'Fast + accurate balance'
            },
            'gemini': {
                'name': 'Google Gemini',
                'speed': '~2.5s',
                'accuracy': 'Good (92%+)',
                'cost': 'FREE tier',
                'arabic': 'Good',
                'best_for': 'Development/testing'
            },
            'elevenlabs': {
                'name': 'ElevenLabs',
                'speed': '~0.68s ⚡',
                'accuracy': 'High (94%+)',
                'cost': 'Varies by plan',
                'arabic': 'Excellent',
                'best_for': 'Speed (fastest!)'
            },
            'amazon_transcribe': {
                'name': 'Amazon Transcribe',
                'speed': '~1.2s',
                'accuracy': 'High (93%+)',
                'cost': '$0.024/min',
                'arabic': 'Good',
                'best_for': 'AWS integration'
            }
        }
    
    @classmethod
    def get_recommended(cls, priority: str = 'speed') -> str:
        """
        Get recommended provider based on priority
        
        Args:
            priority: 'speed', 'accuracy', 'cost', or 'arabic'
        
        Returns:
            Recommended engine name
        """
        recommendations = {
            'speed': 'elevenlabs',  # 0.68s - fastest
            'accuracy': 'openai_whisper',  # 95%+ - most accurate
            'cost': 'gemini',  # FREE tier
            'arabic': 'elevenlabs',  # Excellent + fast
            'balanced': 'deepgram'  # Good balance of all
        }
        
        return recommendations.get(priority.lower(), 'elevenlabs')


def get_stt_provider(engine: Optional[str] = None) -> BaseSTTProvider:
    """
    Convenience function to get STT provider
    
    Args:
        engine: Provider name (defaults to STT_ENGINE env var)
    
    Returns:
        STT provider instance
    
    Example:
        from stt_factory import get_stt_provider
        
        # Uses STT_ENGINE environment variable
        stt = get_stt_provider()
        
        # Or specify directly
        stt = get_stt_provider('elevenlabs')
        
        # Transcribe phone call
        transcript = await stt.transcribe_file('call_audio.wav', language='ar-SA')
    """
    return STTFactory.create(engine)


# Example usage
if __name__ == '__main__':
    import asyncio
    
    async def demo():
        """Demo of STT Factory"""
        
        print("📋 Available STT Providers:")
        print("="*60)
        
        providers = STTFactory.list_providers()
        for key, info in providers.items():
            print(f"\n🔷 {info['name']} ({key})")
            print(f"   Speed: {info['speed']}")
            print(f"   Accuracy: {info['accuracy']}")
            print(f"   Cost: {info['cost']}")
            print(f"   Arabic: {info['arabic']}")
            print(f"   Best for: {info['best_for']}")
        
        print("\n" + "="*60)
        print("🎯 Recommendations:")
        print(f"   For speed: {STTFactory.get_recommended('speed')}")
        print(f"   For accuracy: {STTFactory.get_recommended('accuracy')}")
        print(f"   For cost: {STTFactory.get_recommended('cost')}")
        print(f"   For Arabic: {STTFactory.get_recommended('arabic')}")
        
        print("\n" + "="*60)
        print("📝 Usage Example:")
        print("   export STT_ENGINE=elevenlabs")
        print("   stt = get_stt_provider()")
        print("   transcript = await stt.transcribe_file('call.wav', 'ar-SA')")
    
    asyncio.run(demo())
