"""
Real-Time Phone Call STT Handler
Optimized for single call transcription with caching
"""

import os
import time
import hashlib
import json
import logging
from pathlib import Path
from typing import Optional
from stt_factory import get_stt_provider

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PhoneCallSTT:
    """
    Optimized STT for real-time phone call transcription
    
    Features:
    - Fastest provider (ElevenLabs by default)
    - Caching for repeat callers
    - Audio optimization
    - Performance tracking
    
    Perfect for:
    - Voice bots
    - IVR systems
    - Customer service automation
    """
    
    def __init__(
        self,
        enable_cache: bool = True,
        cache_dir: str = 'call_cache'
    ):
        """
        Initialize phone call STT handler
        
        Args:
            engine: STT provider name (defaults to STT_ENGINE env var or 'elevenlabs')
            enable_cache: Enable caching for repeat phrases
            cache_dir: Directory for cache files
        """
        engine = os.getenv("STT_ENGINE", "elevenlabs")
        # Initialize STT provider
        self.stt = get_stt_provider(engine)
        
        # Setup cache
        self.enable_cache = enable_cache
        if enable_cache:
            self.cache_dir = Path(cache_dir)
            self.cache_dir.mkdir(exist_ok=True)
        
        # Performance tracking
        self.call_count = 0
        self.total_time = 0.0
        self.cache_hits = 0
        
        logger.info(f"✅ PhoneCallSTT initialized")
        logger.info(f"   Provider: {self.stt.provider_name}")
        logger.info(f"   Caching: {'Enabled' if enable_cache else 'Disabled'}")
    
    def _get_cache_key(self, audio_path: str, language: str) -> str:
        """Generate cache key for audio"""
        with open(audio_path, 'rb') as f:
            audio_hash = hashlib.md5(f.read()).hexdigest()
        return f"{audio_hash}_{language}"
    
    def _get_cached_transcript(self, cache_key: str) -> Optional[str]:
        """Get cached transcript if available"""
        if not self.enable_cache:
            return None
        
        cache_file = self.cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.cache_hits += 1
                logger.info(f"💾 Cache HIT: {cache_file.name} (0.00s)")
                return data['transcript']
            except Exception as e:
                logger.warning(f"⚠️  Cache read error: {e}")
        return None
    
    def _save_to_cache(self, cache_key: str, transcript: str):
        """Save transcript to cache"""
        if not self.enable_cache:
            return
        
        cache_file = self.cache_dir / f"{cache_key}.json"
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'transcript': transcript,
                    'timestamp': time.time()
                }, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"⚠️  Cache write error: {e}")
    
    async def transcribe_call(
        self,
        audio_path: str,
        language: str = 'ar-SA',
        caller_id: Optional[str] = None
    ) -> dict:
        """
        Transcribe phone call audio
        
        Args:
            audio_path: Path to call recording (WAV format)
            language: Language code (ar-SA, en-US, etc.)
            caller_id: Optional caller ID for logging
        
        Returns:
            dict with transcript and metadata
        
        Example:
            result = await stt.transcribe_call(
                'call_recording.wav',
                language='ar-SA',
                caller_id='+966501234567'
            )
            
            print(result['transcript'])
            # "مرحبا، أريد أن أطلب طعاما"
        """
        start_time = time.time()
        self.call_count += 1
        
        # Log call info
        call_info = f"Call #{self.call_count}"
        if caller_id:
            call_info += f" from {caller_id}"
        logger.info(f"📞 Processing {call_info}")
        
        # Check cache first
        cache_key = self._get_cache_key(audio_path, language)
        cached_transcript = self._get_cached_transcript(cache_key)
        
        if cached_transcript:
            duration = time.time() - start_time
            return {
                'transcript': cached_transcript,
                'language': language,
                'duration': duration,
                'from_cache': True,
                'call_id': caller_id
            }
        
        # Transcribe with STT provider
        try:
            transcript = await self.stt.transcribe_file(audio_path, language)
            duration = time.time() - start_time
            
            # Save to cache
            self._save_to_cache(cache_key, transcript)
            
            # Update stats
            self.total_time += duration
            
            logger.info(f"✅ Transcribed in {duration:.2f}s")
            logger.info(f"📝 Transcript: {transcript[:100]}...")
            
            return {
                'transcript': transcript,
                'language': language,
                'duration': duration,
                'from_cache': False,
                'call_id': caller_id
            }
            
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"❌ Transcription failed after {duration:.2f}s: {e}")
            raise
    
    async def transcribe_streaming_call(
        self,
        audio_chunks: list,
        language: str = 'ar-SA',
        caller_id: Optional[str] = None
    ) -> dict:
        """
        Transcribe streaming phone call audio
        For Twilio Media Streams or similar real-time audio
        
        Args:
            audio_chunks: List of audio chunks (μ-law encoded)
            language: Language code
            caller_id: Optional caller ID
        
        Returns:
            dict with transcript and metadata
        """
        start_time = time.time()
        self.call_count += 1
        
        logger.info(f"📞 Processing streaming call #{self.call_count}")
        logger.info(f"   Chunks: {len(audio_chunks)}")
        
        try:
            transcript = await self.stt.transcribe_stream(audio_chunks, language)
            duration = time.time() - start_time
            
            self.total_time += duration
            
            logger.info(f"✅ Transcribed stream in {duration:.2f}s")
            logger.info(f"📝 Transcript: {transcript[:100]}...")
            
            return {
                'transcript': transcript,
                'language': language,
                'duration': duration,
                'chunks_processed': len(audio_chunks),
                'call_id': caller_id
            }
            
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"❌ Stream transcription failed after {duration:.2f}s: {e}")
            raise
    
    def get_stats(self) -> dict:
        """Get performance statistics"""
        avg_time = self.total_time / self.call_count if self.call_count > 0 else 0
        cache_rate = (self.cache_hits / self.call_count * 100) if self.call_count > 0 else 0
        
        return {
            'total_calls': self.call_count,
            'cache_hits': self.cache_hits,
            'cache_hit_rate': f"{cache_rate:.1f}%",
            'avg_duration': f"{avg_time:.2f}s",
            'total_time': f"{self.total_time:.2f}s",
            'provider': self.stt.provider_name
        }
    
    def clear_cache(self):
        """Clear all cached transcripts"""
        if not self.enable_cache:
            return
        
        count = 0
        for cache_file in self.cache_dir.glob('*.json'):
            cache_file.unlink()
            count += 1
        
        logger.info(f"🗑️  Cleared {count} cache files")


# Example usage
async def example_voice_bot():
    """Example: Voice bot for food ordering"""
    
    # Initialize with fastest provider (ElevenLabs)
    stt = PhoneCallSTT( enable_cache=True)
    
    # Simulate incoming call
    caller_id = '+966501234567'
    audio_file = 'arabic.wav'  # Customer says "مرحبا، أريد أن أطلب طعاما"
    
    print(f"\n📞 Incoming call from {caller_id}")
    print("="*60)
    
    # Transcribe call
    result = await stt.transcribe_call(
        audio_path=audio_file,
        language='ar-SA',
        caller_id=caller_id
    )
    
    print(f"\n📝 Customer said: {result['transcript']}")
    print(f"⏱️  Processed in: {result['duration']:.2f}s")
    print(f"💾 From cache: {result['from_cache']}")
    
    # Process with your AI/LLM here
    # bot_response = await your_llm.process(result['transcript'])
    
    # Simulate same customer calling again
    print(f"\n📞 Same customer calls again...")
    print("="*60)
    
    result2 = await stt.transcribe_call(
        audio_path=audio_file,
        language='ar-SA',
        caller_id=caller_id
    )
    
    print(f"\n📝 Customer said: {result2['transcript']}")
    print(f"⏱️  Processed in: {result2['duration']:.2f}s (instant from cache!)")
    print(f"💾 From cache: {result2['from_cache']}")
    
    # Show statistics
    print("\n📊 Statistics:")
    print("="*60)
    stats = stt.get_stats()
    for key, value in stats.items():
        print(f"   {key}: {value}")


if __name__ == '__main__':
    import asyncio
    
    print("🎯 Phone Call STT Demo")
    print("="*60)
    print("Optimized for: Real-time phone call transcription")
    print("Provider: ElevenLabs (fastest - 0.68s)")
    print("Features: Caching, optimization, performance tracking")
    print()
    
    # Run example
    asyncio.run(example_voice_bot())
