"""
Real-Time Phone Call STT Handler
Optimized for single call transcription without caching
Includes real-time microphone streaming with pause detection
"""

import os
import time
import logging
import wave
import io
import asyncio
import random
from typing import Optional
from dotenv import load_dotenv

from speach_to_text.stt_factory import get_stt_provider
from speach_to_text.tts_factory import get_tts_provider

from conversation_manager.conversation_manager import ConversationManager
import string
from datetime import datetime, timezone

# Load environment variables from .env file
load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PhoneCallSTT:
    """
    Optimized STT for real-time phone call transcription

    Features:
    - Fastest provider (ElevenLabs by default)
    - Performance tracking
    - Simple and clean (no caching)
    - Real-time microphone streaming with pause detection

    Perfect for:
    - Voice bots
    - IVR systems
    - Customer service automation
    - Real-time voice input
    """

    def __init__(self):
        """
        Initialize phone call STT handler

        Args:
            engine: STT provider name (defaults to STT_ENGINE env var or 'elevenlabs')
        """
        # Initialize STT provider
        engine = os.getenv("STT_ENGINE")
        self.stt = get_stt_provider(engine)

        tts_engine = os.getenv("TTS_ENGINE")
        self.tts = get_tts_provider(tts_engine)

        # Performance tracking
        self.call_count = 0
        self.total_time = 0.0

        logger.info(f"✅ PhoneCallSTT initialized")
        logger.info(f"   Provider: {self.stt.provider_name}")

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

        # Transcribe with STT provider
        try:
            transcript = await self.stt.transcribe_file(audio_path, language)
            duration = time.time() - start_time

            # Update stats
            self.total_time += duration

            logger.info(f"✅ Transcribed in {duration:.2f}s")
            logger.info(f"📝 Transcript: {transcript[:100]}...")

            return {
                'transcript': transcript,
                'language': language,
                'duration': duration,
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

    async def transcribe_audio_buffer(
        self,
        audio_buffer: bytes,
        sample_rate: int,
        language: str = 'ar-SA'
    ) -> str:
        """
        Transcribe audio from buffer (for microphone streaming)

        Args:
            audio_buffer: Raw audio data (PCM 16-bit)
            sample_rate: Sample rate (e.g., 16000)
            language: Language code

        Returns:
            Transcribed text
        """
        import tempfile

        # Create temporary WAV file
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Write audio buffer to WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)  # Mono
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(sample_rate)
                wf.writeframes(audio_buffer)

            # Transcribe
            result = await self.transcribe_call(temp_path, language)
            return result['transcript']

        finally:
            # Cleanup temp file
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    async def stream_from_microphone(
        self,
        language: str = 'ar-SA',
        silence_threshold: float = 50,  # RMS threshold for silence
        silence_duration: float = 1,  # Seconds of silence before transcribing
        sample_rate: int = 16000,
        chunk_duration: float = 0.1,  # 100ms chunks
        min_audio_length: float = 0.5  # Minimum audio length in seconds
    ):
        """
        Stream audio from microphone and transcribe on pauses

        This creates an infinite loop that:
        1. Records audio from microphone
        2. Detects when user pauses (silence)
        3. Transcribes the recorded audio
        4. Repeats forever

        Args:
            language: Language code (ar-SA, en-US, etc.)
            silence_threshold: RMS threshold to detect silence (lower = more sensitive)
            silence_duration: How long to wait in silence before transcribing
            sample_rate: Audio sample rate (16000 recommended)
            chunk_duration: How often to check for audio (seconds)
            min_audio_length: Minimum audio length to transcribe (seconds)

        Example:
            stt = PhoneCallSTT()
            await stt.stream_from_microphone(language='en-US')
            # Now speak into your microphone!
            # When you pause, it will transcribe and print the text
        """
        try:
            import pyaudio
            import numpy as np
        except ImportError:
            logger.error("❌ PyAudio not installed. Run: pip install pyaudio numpy")
            logger.info("💡 On Mac: brew install portaudio && pip install pyaudio")
            logger.info("💡 On Linux: sudo apt-get install portaudio19-dev && pip install pyaudio")
            logger.info("💡 On Windows: pip install pipwin && pipwin install pyaudio")
            return

        logger.info("🎤 Starting microphone streaming...")
        logger.info(f"   Language: {language}")
        logger.info(f"   Silence threshold: {silence_threshold}")
        logger.info(f"   Silence duration: {silence_duration}s")
        logger.info(f"   Sample rate: {sample_rate}Hz")
        logger.info(f"   Minimum audio length: {min_audio_length}s")
        logger.info("")

        # Initialize PyAudio
        p = pyaudio.PyAudio()

        # List available devices for debugging
        logger.info("📡 Available audio devices:")
        for i in range(p.get_device_count()):
            info = p.get_device_info_by_index(i)
            if info['maxInputChannels'] > 0:  # Only show input devices
                logger.info(f"   [{i}] {info['name']} (Channels: {info['maxInputChannels']})")

        # Get default input device
        default_input = p.get_default_input_device_info()
        logger.info(f"\n🎤 Using: {default_input['name']}")
        logger.info("")
        logger.info("🗣️  Start speaking! The system will transcribe when you pause.")
        logger.info("   Press Ctrl+C to stop.")
        logger.info("")

        # Open microphone stream
        chunk_size = int(sample_rate * chunk_duration)

        try:
            stream = p.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=sample_rate,
                input=True,
                frames_per_buffer=chunk_size,
                input_device_index=default_input['index']
            )
        except Exception as e:
            logger.error(f"❌ Failed to open microphone: {e}")
            logger.info("💡 Try running as administrator or check microphone permissions")
            p.terminate()
            return

        logger.info("✅ Microphone stream opened successfully")
        logger.info("")

        try:
            audio_buffer = []
            silence_start = None
            is_speaking = False
            frames_recorded = 0

            while True:
                try:
                    # Read audio chunk
                    data = stream.read(chunk_size, exception_on_overflow=False)
                    audio_chunk = np.frombuffer(data, dtype=np.int16)

                    # Calculate RMS (volume) with safety check
                    if len(audio_chunk) > 0:
                        rms = np.sqrt(np.mean(np.abs(audio_chunk.astype(np.float32))**2))
                    else:
                        rms = 0

                    # Debug: Print RMS every second
                    if frames_recorded % 10 == 0:  # Every 1 second at 0.1s chunks
                        logger.debug(f"🔊 Current RMS: {rms:.2f} (threshold: {silence_threshold})")

                    frames_recorded += 1

                    # Detect speech vs silence
                    if rms > silence_threshold:
                        # Speaking detected
                        if not is_speaking:
                            logger.info("🗣️  Speaking detected...")
                            is_speaking = True
                        audio_buffer.append(data)
                        silence_start = None

                    else:
                        # Silence detected
                        if is_speaking:
                            # Still add to buffer during silence (to avoid cutting off)
                            audio_buffer.append(data)

                            if silence_start is None:
                                silence_start = time.time()
                            else:
                                # Check if silence duration exceeded
                                silence_time = time.time() - silence_start

                                if silence_time >= silence_duration:
                                    # Pause detected - transcribe!
                                    if audio_buffer:
                                        # Calculate audio length
                                        audio_length = len(audio_buffer) * chunk_duration

                                        if audio_length >= min_audio_length:
                                            logger.info(f"⏸️  Pause detected ({silence_time:.1f}s)")
                                            logger.info(f"🎵 Audio length: {audio_length:.1f}s")
                                            logger.info("🔄 Transcribing...")

                                            # Combine audio chunks
                                            audio_data = b''.join(audio_buffer)

                                            try:
                                                # Transcribe
                                                transcript = await self.transcribe_audio_buffer(
                                                    audio_data,
                                                    sample_rate,
                                                    language
                                                )



                                                # Print result
                                                logger.info("")
                                                logger.info("="*60)
                                                logger.info(f"📝 TRANSCRIPT: {transcript}")
                                                logger.info("="*60)
                                                logger.info("")
                                                ai_response = await conversation.handle_user_input(transcript)
                                                logger.info("")
                                                logger.info("=" * 60)
                                                logger.info(f"📝 AI RESPONSE: {ai_response}")
                                                logger.info("=" * 60)
                                                logger.info("")
                                                print("⏳ Synthesizing...")
                                                audio_bytes = await self.tts.synthesize(
                                                    text=ai_response,
                                                    language=language
                                                )

                                                print(f"✅ Synthesized {len(audio_bytes)} bytes")
                                                play_audio(audio_bytes)

                                                # You can process the transcript here
                                                # Example: await your_llm.process(transcript)

                                            except Exception as e:
                                                logger.error(f"❌ Transcription error: {e}")
                                        else:
                                            logger.info(f"⏭️  Audio too short ({audio_length:.1f}s), skipping...")

                                    # Reset for next recording
                                    audio_buffer = []
                                    is_speaking = False
                                    silence_start = None

                                    logger.info("🎤 Ready for next input...")
                                    logger.info("")

                    # Small async yield to allow other tasks
                    await asyncio.sleep(0.001)

                except IOError as e:
                    logger.warning(f"⚠️  Audio buffer overflow: {e}")
                    continue

        except KeyboardInterrupt:
            logger.info("\n\n⏹️  Stopping microphone stream...")

        finally:
            # Cleanup
            stream.stop_stream()
            stream.close()
            p.terminate()
            logger.info("✅ Microphone stream stopped")

    def get_stats(self) -> dict:
        """Get performance statistics"""
        avg_time = self.total_time / self.call_count if self.call_count > 0 else 0

        return {
            'total_calls': self.call_count,
            'avg_duration': f"{avg_time:.2f}s",
            'total_time': f"{self.total_time:.2f}s",
            'provider': self.stt.provider_name
        }


# Example usage
async def example_voice_bot():
    """Example: Voice bot for food ordering"""

    # Initialize with fastest provider (ElevenLabs)
    stt = PhoneCallSTT()

    # Simulate incoming call
    caller_id = '+966501234567'
    audio_file = '../speach_to_text/english.wav'  # Customer says "مرحبا، أريد أن أطلب طعاما"
    #language = 'ar-SA'
    language = 'en-US'
    print(f"\n📞 Incoming call from {caller_id}")
    print("="*60)

    # Transcribe call
    result = await stt.transcribe_call(
        audio_path=audio_file,
        language=language,
        caller_id=caller_id
    )

    print(f"\n📝 Customer said: {result['transcript']}")
    print(f"⏱️  Processed in: {result['duration']:.2f}s")

    # Process with your AI/LLM here
    # bot_response = await your_llm.process(result['transcript'])

    # Show statistics
    print("\n📊 Statistics:")
    print("="*60)
    stats = stt.get_stats()
    for key, value in stats.items():
        print(f"   {key}: {value}")


async def example_microphone_streaming():
    """Example: Real-time microphone streaming with pause detection"""

    stt = PhoneCallSTT()

    print("\n🎤 Microphone Streaming Demo")
    print("="*60)
    print("This will continuously listen to your microphone.")
    print("When you pause speaking, it will transcribe what you said.")
    print("Press Ctrl+C to stop.")
    print("="*60)
    print()

    # Start streaming (infinite loop)
    await stt.stream_from_microphone(
        language='en-US',  # Change to 'ar-SA' for Arabic
        silence_threshold=300,  # Lower threshold for better detection (was 500)
        silence_duration=1.5,  # 1.5 seconds of silence triggers transcription
        min_audio_length=0.5  # Minimum 0.5 seconds of audio to transcribe
    )

def play_audio(audio_bytes: bytes):
    """
    Play audio through speakers

    Args:
        audio_bytes: Audio data to play
    """
    try:
        from pydub import AudioSegment
        from pydub.playback import play
        import io

        # Load audio from bytes
        audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")

        # Play
        print("🔊 Playing audio...")
        play(audio)
        print("✅ Playback complete")

    except ImportError:
        print("❌ pydub not installed. Run: pip install pydub")
        print("💡 Also need ffmpeg:")
        print("   - Mac: brew install ffmpeg")
        print("   - Linux: sudo apt-get install ffmpeg")
        print("   - Windows: Download from https://ffmpeg.org/")
    except Exception as e:
        print(f"❌ Playback error: {e}")

def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))

if __name__ == '__main__':
    import asyncio
    import sys
    business_phone = "+13434299992" # Masrawy
    customer_phone = "+16476248506"
    random_string = generate_random_string(min_length=10, max_length=10)
    call_sid = f"hany_{random_string}"

    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    asyncio.run( conversation.initialize())
    print("🎯 Phone Call STT - Microphone Streaming Mode")
    print("=" * 60)
    asyncio.run(example_microphone_streaming())
    # if len(sys.argv) > 1 and sys.argv[1] == '--microphone':
    #     # Run microphone streaming mode
    #     print("🎯 Phone Call STT - Microphone Streaming Mode")
    #     print("="*60)
    #     asyncio.run(example_microphone_streaming())
    # else:
    #     # Run file transcription demo
    #     print("🎯 Phone Call STT Demo")
    #     print("="*60)
    #     print("Optimized for: Real-time phone call transcription")
    #     print("Provider: ElevenLabs (fastest - 0.68s)")
    #     print("Features: Simple, fast, no caching")
    #     print()
    #     print("💡 To run microphone streaming: python phone_call_stt.py --microphone")
    #     print()
    #
    #     # Run example
    #     asyncio.run(example_voice_bot())