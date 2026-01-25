"""
STT Testing Module
Test all STT providers with the same audio file

Uses the new modular architecture:
- Imports providers from stt_providers.py
- Uses factory from stt_factory.py
- Clean separation of testing and production code

Usage:
    python hany_stt.py --provider all
    python hany_stt.py --provider elevenlabs --file arabic.wav
    python hany_stt.py --provider openai_whisper --language ar-SA
    python hany_stt.py --provider gemini --mode detect
"""

import os
import asyncio
import logging
import time
import wave
import warnings
import argparse
from typing import List
from pathlib import Path
from dotenv import load_dotenv

# Suppress audioop deprecation warning
warnings.filterwarnings('ignore', category=DeprecationWarning, module='audioop')
import audioop

# Import from new modular architecture
from speach_to_text.stt_factory import STTFactory
from speach_to_text.stt_providers import BaseSTTProvider

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment
load_dotenv()


# ============================================================================
# TESTING UTILITIES
# ============================================================================

def simulate_twilio_chunks(wav_file: str, chunk_duration_ms: int = 20) -> List[bytes]:
    """
    Simulate Twilio Media Streams audio chunks
    
    Twilio sends:
    - μ-law encoded audio
    - 8kHz sample rate
    - 20ms chunks (160 bytes each)
    
    Args:
        wav_file: Path to WAV file
        chunk_duration_ms: Chunk duration in milliseconds
    
    Returns:
        List of μ-law encoded audio chunks
    """
    with wave.open(wav_file, 'rb') as wf:
        # Get audio parameters
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        framerate = wf.getframerate()
        
        logger.info(f"📦 Simulating Twilio chunks from: {wav_file}")
        logger.info(f"   Original: {framerate}Hz, {channels}ch, {sample_width*8}bit")
        
        # Read all audio data
        audio_data = wf.readframes(wf.getnframes())
    
    # Convert to mono if stereo
    if channels == 2:
        audio_data = audioop.tomono(audio_data, sample_width, 0.5, 0.5)
    
    # Resample to 8kHz (Twilio rate)
    if framerate != 8000:
        audio_data, _ = audioop.ratecv(
            audio_data,
            sample_width,
            1,  # mono
            framerate,
            8000,  # target rate
            None
        )
    
    # Convert to μ-law (Twilio format)
    ulaw_data = audioop.lin2ulaw(audio_data, sample_width)
    
    logger.info(f"   Twilio format: 8000Hz, 1ch, μ-law")
    
    # Split into chunks
    chunk_size = int(8000 * (chunk_duration_ms / 1000))  # samples per chunk
    chunks = []
    
    for i in range(0, len(ulaw_data), chunk_size):
        chunk = ulaw_data[i:i + chunk_size]
        if len(chunk) == chunk_size:  # Only full chunks
            chunks.append(chunk)
    
    logger.info(f"   Created {len(chunks)} chunks of {chunk_duration_ms}ms each")
    
    return chunks


def create_sample_audio(output_file: str = 'english.wav'):
    """Create a simple test audio file (tone)"""
    import numpy as np
    
    sample_rate = 16000
    duration = 3  # seconds
    frequency = 440  # Hz (A note)
    
    # Generate tone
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


def create_arabic_sample_audio(output_file: str = 'arabic.wav'):
    """Create Arabic speech sample using gTTS"""
    try:
        from gtts import gTTS
        from pydub import AudioSegment
        import tempfile
        
        # Arabic text: "Hello, I would like to order food"
        arabic_text = "مرحبا، أريد أن أطلب طعام"
        
        logger.info(f"📝 Text: {arabic_text}")
        logger.info(f"🎤 Generating Arabic speech...")
        
        # Generate speech
        tts = gTTS(text=arabic_text, lang='ar', slow=False)
        
        # Save to temp MP3
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            temp_mp3 = f.name
        
        tts.save(temp_mp3)
        
        # Convert to WAV
        audio = AudioSegment.from_mp3(temp_mp3)
        audio = audio.set_frame_rate(16000).set_channels(1)
        audio.export(output_file, format='wav')
        
        # Cleanup
        os.unlink(temp_mp3)
        
        logger.info(f"✅ Created Arabic speech sample: {output_file}")
        logger.info(f"   Text: '{arabic_text}'")
        
    except ImportError as e:
        logger.error(f"❌ Missing dependency: {e}")
        logger.info("💡 Install with: pip install gtts pydub")
        logger.info("💡 Also need ffmpeg: brew install ffmpeg (Mac) or apt-get install ffmpeg (Linux)")


# ============================================================================
# TESTING FUNCTIONS
# ============================================================================

async def hany_provider_file(provider: BaseSTTProvider, audio_file: str, language: str) -> dict:
    """Test file mode transcription"""
    logger.info("="*80)
    logger.info(f"🧪 Testing {provider.provider_name} - File Mode")
    logger.info("="*80)
    
    start_time = time.time()
    
    try:
        transcript = await provider.transcribe_file(audio_file, language)
        duration = time.time() - start_time
        
        logger.info("✅ Success!")
        logger.info(f"⏱️  Time: {duration:.2f}s")
        logger.info(f"📝 Transcript: {transcript}")
        
        return {
            'mode': 'file',
            'success': True,
            'duration': duration,
            'transcript': transcript
        }
        
    except Exception as e:
        duration = time.time() - start_time
        logger.error(f"❌ Error: {e}")
        return {
            'mode': 'file',
            'success': False,
            'duration': duration,
            'error': str(e)
        }


async def hany_provider_stream(provider: BaseSTTProvider, audio_file: str, language: str) -> dict:
    """Test streaming mode transcription"""
    logger.info("="*80)
    logger.info(f"🧪 Testing {provider.provider_name} - Stream Mode (Simulated Twilio)")
    logger.info("="*80)
    
    # Simulate Twilio chunks
    chunks = simulate_twilio_chunks(audio_file)
    
    start_time = time.time()
    
    try:
        transcript = await provider.transcribe_stream(chunks, language)
        duration = time.time() - start_time
        
        logger.info("✅ Success!")
        logger.info(f"⏱️  Time: {duration:.2f}s")
        logger.info(f"📦 Processed {len(chunks)} chunks")
        logger.info(f"📝 Transcript: {transcript}")
        
        return {
            'mode': 'stream',
            'success': True,
            'duration': duration,
            'transcript': transcript,
            'chunks': len(chunks)
        }
        
    except Exception as e:
        duration = time.time() - start_time
        logger.error(f"❌ Error: {e}")
        return {
            'mode': 'stream',
            'success': False,
            'duration': duration,
            'error': str(e)
        }


async def hany_language_detection(provider: BaseSTTProvider, audio_file: str) -> dict:
    """Test language detection"""
    logger.info("="*80)
    logger.info(f"🌍 Testing {provider.provider_name} - Language Detection")
    logger.info("="*80)
    
    start_time = time.time()
    
    try:
        detected_language = await provider.detect_language(audio_file)
        duration = time.time() - start_time
        
        logger.info("✅ Success!")
        logger.info(f"⏱️  Time: {duration:.2f}s")
        logger.info(f"🌍 Detected Language: {detected_language}")
        
        return {
            'mode': 'detect',
            'success': True,
            'duration': duration,
            'language': detected_language
        }
        
    except Exception as e:
        duration = time.time() - start_time
        logger.error(f"❌ Error: {e}")
        return {
            'mode': 'detect',
            'success': False,
            'duration': duration,
            'error': str(e)
        }


async def hany_all_providers(audio_file: str, language: str, mode: str = 'both'):
    """Test all available providers"""
    logger.info("="*80)
    logger.info(f"🎯 Testing All Providers with: {audio_file}")
    logger.info("="*80)
    
    results = {}
    
    # Get all providers
    for provider_name in STTFactory.PROVIDERS.keys():
        try:
            # Create provider
            provider = STTFactory.create(provider_name)
            
            # Test based on mode
            provider_results = []
            
            if mode in ['file', 'both', 'all']:
                result = await hany_provider_file(provider, audio_file, language)
                provider_results.append(result)
            
            if mode in ['stream', 'both', 'all']:
                result = await hany_provider_stream(provider, audio_file, language)
                provider_results.append(result)
            
            if mode in ['detect', 'all']:
                result = await hany_language_detection(provider, audio_file)
                provider_results.append(result)
            
            results[provider_name] = provider_results
            
        except Exception as e:
            logger.error(f"❌ Failed to test {provider_name}: {e}")
            results[provider_name] = [{'success': False, 'error': str(e)}]
    
    # Print summary
    print_hany_summary(results)


def print_hany_summary(results: dict):
    """Print formatted test summary"""
    logger.info("")
    logger.info("="*80)
    logger.info("📊 TEST SUMMARY")
    logger.info("="*80)
    
    for provider_name, provider_results in results.items():
        logger.info(f"🔷 {provider_name.upper()}")
        
        for result in provider_results:
            mode = result.get('mode', 'unknown')
            success = result.get('success', False)
            duration = result.get('duration', 0)
            
            status = "✅" if success else "❌"
            logger.info(f"  {mode:10s} {status}    {duration:.2f}s")
            
            if success and 'transcript' in result:
                transcript = result['transcript']
                if len(transcript) > 100:
                    transcript = transcript[:100] + "..."
                logger.info(f"    → {transcript}")
        
        logger.info("")


# ============================================================================
# MAIN CLI
# ============================================================================

async def main():
    """Main test runner"""
    parser = argparse.ArgumentParser(description='Test STT providers')
    
    parser.add_argument(
        '--provider',
        type=str,
        default='all',
        help='Provider to test (all, elevenlabs, openai_whisper, deepgram, gemini, amazon_transcribe)'
    )
    
    parser.add_argument(
        '--file',
        type=str,
        default='arabic.wav',
        help='Audio file to test'
    )
    
    parser.add_argument(
        '--language',
        type=str,
        default='ar-SA',
        help='Language code (ar-SA, en-US, etc.)'
    )
    
    parser.add_argument(
        '--mode',
        type=str,
        default='both',
        choices=['file', 'stream', 'both', 'detect', 'all'],
        help='Test mode'
    )
    
    parser.add_argument(
        '--create-sample',
        action='store_true',
        help='Create English sample audio'
    )
    
    parser.add_argument(
        '--create-arabic-sample',
        action='store_true',
        help='Create Arabic sample audio'
    )
    
    args = parser.parse_args()
    
    # Create sample audio if requested
    if args.create_sample:
        create_sample_audio(args.file)
        logger.info(f"✅ Created sample audio: {args.file}")
        return
    
    if args.create_arabic_sample:
        create_arabic_sample_audio(args.file)
        return
    
    # Check if audio file exists
    if not os.path.exists(args.file):
        logger.error(f"❌ Audio file not found: {args.file}")
        logger.info("💡 Create one with: --create-sample or --create-arabic-sample")
        return
    
    # Test providers
    if args.provider.lower() == 'all':
        await hany_all_providers(args.file, args.language, args.mode)
    else:
        try:
            provider = STTFactory.create(args.provider)
            
            if args.mode in ['file', 'both', 'all']:
                await hany_provider_file(provider, args.file, args.language)
            
            if args.mode in ['stream', 'both', 'all']:
                await hany_provider_stream(provider, args.file, args.language)
            
            if args.mode in ['detect', 'all']:
                await hany_language_detection(provider, args.file)
                
        except Exception as e:
            logger.error(f"❌ Test failed: {e}")


if __name__ == '__main__':
    asyncio.run(main())
