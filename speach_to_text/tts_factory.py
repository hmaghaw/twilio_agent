"""
TTS Factory
Selects TTS provider based on TTS_ENGINE environment variable
"""

import os
import logging
from typing import Optional
from dotenv import load_dotenv
from speach_to_text.tts_providers import (
    BaseTTSProvider,
    OpenAITTS,
    ElevenLabsTTS,
    GoogleTTS,
    AmazonPollyTTS,
    DeepgramTTS,
    gTTS_Provider
)

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)


class TTSFactory:
    """Factory for creating TTS provider instances"""

    PROVIDERS = {
        'openai': OpenAITTS,
        'openai_tts': OpenAITTS,  # Alias
        'elevenlabs': ElevenLabsTTS,
        'elevenlabs_tts': ElevenLabsTTS,  # Alias
        'google': GoogleTTS,
        'google_tts': GoogleTTS,  # Alias
        'amazon_polly': AmazonPollyTTS,
        'aws_polly': AmazonPollyTTS,  # Alias
        'polly': AmazonPollyTTS,  # Alias
        'deepgram': DeepgramTTS,
        'deepgram_tts': DeepgramTTS,  # Alias
        'gtts': gTTS_Provider,
        'google_free': gTTS_Provider,  # Alias
    }

    @classmethod
    def create(cls, engine: Optional[str] = None) -> BaseTTSProvider:
        """
        Create TTS provider based on engine name

        Args:
            engine: Provider name (defaults to TTS_ENGINE env var)

        Returns:
            TTS provider instance

        Raises:
            ValueError: If engine not found or not configured

        Examples:
            # Using environment variable
            export TTS_ENGINE=elevenlabs
            tts = TTSFactory.create()

            # Using parameter
            tts = TTSFactory.create('openai')
        """
        # Get engine from parameter or environment
        if engine is None:
            engine = os.getenv('TTS_ENGINE', 'elevenlabs')  # Default to ElevenLabs

        engine = engine.lower().strip()

        # Get provider class
        provider_class = cls.PROVIDERS.get(engine)

        if not provider_class:
            available = ', '.join(cls.PROVIDERS.keys())
            raise ValueError(
                f"Unknown TTS engine: '{engine}'. "
                f"Available: {available}"
            )

        # Try to create instance
        try:
            provider = provider_class()
            logger.info(f"✅ Created TTS provider: {engine}")
            return provider

        except ValueError as e:
            # Configuration error (missing API keys, credentials, etc.)
            logger.error(f"❌ Configuration error for {engine}: {e}")
            logger.info("")
            logger.info("💡 SOLUTION:")
            logger.info(f"   1. Check your .env file for required credentials")
            logger.info(f"   2. OR change TTS_ENGINE to a different provider")
            logger.info(f"   3. Available providers: {', '.join(cls.PROVIDERS.keys())}")
            logger.info("")
            logger.info("💡 QUICK FIX:")
            logger.info("   export TTS_ENGINE=elevenlabs")
            logger.info("   export ELEVENLABS_API_KEY=your-key")
            logger.info("")
            raise

        except ImportError as e:
            # Missing library
            logger.error(f"❌ Missing library for {engine}: {e}")
            raise

        except Exception as e:
            logger.error(f"❌ Failed to create {engine}: {e}")
            raise

    @classmethod
    def list_providers(cls) -> dict:
        """List all available providers with descriptions"""
        return {
            'openai': {
                'name': 'OpenAI TTS',
                'quality': 'High',
                'speed': 'Fast (~1s)',
                'cost': '$15/1M chars',
                'voices': 6,
                'languages': 'Multi',
                'best_for': 'High quality, fast'
            },
            'elevenlabs': {
                'name': 'ElevenLabs',
                'quality': 'Highest',
                'speed': 'Fast (~1s)',
                'cost': 'Varies',
                'voices': 'Many',
                'languages': 'Multi (excellent Arabic)',
                'best_for': 'Most natural, best Arabic'
            },
            'google': {
                'name': 'Google Cloud TTS',
                'quality': 'High',
                'speed': 'Fast (~0.8s)',
                'cost': '$16/1M chars',
                'voices': '400+',
                'languages': '40+',
                'best_for': 'Wide language support'
            },
            'amazon_polly': {
                'name': 'Amazon Polly',
                'quality': 'Good',
                'speed': 'Fast (~1s)',
                'cost': '$4/1M chars',
                'voices': '60+',
                'languages': '30+',
                'best_for': 'AWS integration, cost'
            },
            'deepgram': {
                'name': 'Deepgram Aura',
                'quality': 'High',
                'speed': 'Very Fast (<0.5s)',
                'cost': 'Varies',
                'voices': '12',
                'languages': 'English',
                'best_for': 'Speed, real-time'
            },
            'gtts': {
                'name': 'Google TTS (Free)',
                'quality': 'Good',
                'speed': 'Slow (~2s)',
                'cost': 'FREE',
                'voices': '1 per language',
                'languages': '100+',
                'best_for': 'Free, testing'
            }
        }

    @classmethod
    def get_recommended(cls, priority: str = 'quality') -> str:
        """
        Get recommended provider based on priority

        Args:
            priority: 'quality', 'speed', 'cost', 'arabic', or 'free'

        Returns:
            Recommended engine name
        """
        recommendations = {
            'quality': 'elevenlabs',  # Most natural
            'speed': 'deepgram',  # Fastest (<0.5s)
            'cost': 'amazon_polly',  # Cheapest paid
            'arabic': 'elevenlabs',  # Best Arabic support
            'free': 'gtts',  # Free option
            'balanced': 'openai'  # Good all-around
        }

        return recommendations.get(priority.lower(), 'elevenlabs')


def get_tts_provider(engine: Optional[str] = None) -> BaseTTSProvider:
    """
    Convenience function to get TTS provider

    Args:
        engine: Provider name (defaults to TTS_ENGINE env var)

    Returns:
        TTS provider instance

    Example:
        from tts_factory import get_tts_provider

        # Uses TTS_ENGINE environment variable
        tts = get_tts_provider()

        # Or specify directly
        tts = get_tts_provider('elevenlabs')

        # Synthesize speech
        audio = await tts.synthesize('Hello world', language='en-US')
    """
    return TTSFactory.create(engine)


# Example usage
if __name__ == '__main__':
    import asyncio

    async def demo():
        """Demo of TTS Factory"""

        print("📋 Available TTS Providers:")
        print("="*60)

        providers = TTSFactory.list_providers()
        for key, info in providers.items():
            print(f"\n🔷 {info['name']} ({key})")
            print(f"   Quality: {info['quality']}")
            print(f"   Speed: {info['speed']}")
            print(f"   Cost: {info['cost']}")
            print(f"   Voices: {info['voices']}")
            print(f"   Languages: {info['languages']}")
            print(f"   Best for: {info['best_for']}")

        print("\n" + "="*60)
        print("🎯 Recommendations:")
        print(f"   For quality: {TTSFactory.get_recommended('quality')}")
        print(f"   For speed: {TTSFactory.get_recommended('speed')}")
        print(f"   For cost: {TTSFactory.get_recommended('cost')}")
        print(f"   For Arabic: {TTSFactory.get_recommended('arabic')}")
        print(f"   For free: {TTSFactory.get_recommended('free')}")

        print("\n" + "="*60)
        print("📝 Usage Example:")
        print("   export TTS_ENGINE=elevenlabs")
        print("   tts = get_tts_provider()")
        print("   audio = await tts.synthesize('Hello', language='en-US')")

    asyncio.run(demo())