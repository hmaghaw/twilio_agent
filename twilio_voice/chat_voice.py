"""
Real-Time Phone Call STT Handler
Optimized for single call transcription without caching
Includes real-time microphone streaming with pause detection
WITH INTERRUPTION SUPPORT - Can interrupt AI while speaking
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
import threading

# Load environment variables from .env file
load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class InterruptibleAudioPlayer:
    """
    Audio player that can be interrupted by user speech
    """

    def __init__(self):
        self.is_playing = False
        self.should_stop = False
        self.playback_thread = None

    def play(self, audio_bytes: bytes):
        """
        Play audio in a separate thread so it can be interrupted

        Args:
            audio_bytes: Audio data to play
        """
        self.is_playing = True
        self.should_stop = False

        def _play_audio():
            try:
                from pydub import AudioSegment
                from pydub.playback import play
                import simpleaudio as sa

                # Load audio from bytes
                audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")

                # Convert to raw audio data
                raw_data = audio.raw_data
                sample_rate = audio.frame_rate
                num_channels = audio.channels
                bytes_per_sample = audio.sample_width

                # Play using simpleaudio (supports stopping)
                play_obj = sa.play_buffer(
                    raw_data,
                    num_channels=num_channels,
                    bytes_per_sample=bytes_per_sample,
                    sample_rate=sample_rate
                )

                # Check periodically if we should stop
                while play_obj.is_playing():
                    if self.should_stop:
                        play_obj.stop()
                        logger.info("🛑 Audio playback interrupted!")
                        break
                    time.sleep(0.1)

                if not self.should_stop:
                    logger.info("✅ Playback complete")

            except ImportError as e:
                logger.error("❌ Missing audio library. Run: pip install pydub simpleaudio")
                logger.info("💡 Also need ffmpeg:")
                logger.info("   - Mac: brew install ffmpeg")
                logger.info("   - Linux: sudo apt-get install ffmpeg")
                logger.info("   - Windows: Download from https://ffmpeg.org/")
            except Exception as e:
                logger.error(f"❌ Playback error: {e}")
            finally:
                self.is_playing = False

        # Start playback in separate thread
        self.playback_thread = threading.Thread(target=_play_audio, daemon=True)
        self.playback_thread.start()

    def stop(self):
        """Stop audio playback immediately"""
        if self.is_playing:
            self.should_stop = True
            logger.info("⚠️  Stopping audio playback...")

    def wait_until_done(self):
        """Wait until playback is complete"""
        if self.playback_thread and self.playback_thread.is_alive():
            self.playback_thread.join()


class PhoneCallSTT:
    """
    Optimized STT for real-time phone call transcription

    Features:
    - Fastest provider (ElevenLabs by default)
    - Performance tracking
    - Simple and clean (no caching)
    - Real-time microphone streaming with pause detection
    - INTERRUPTION SUPPORT - Can interrupt AI while speaking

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

        # Audio player with interruption support
        self.audio_player = InterruptibleAudioPlayer()

        logger.info(f"✅ PhoneCallSTT initialized")
        logger.info(f"   STT Provider: {self.stt.provider_name}")
        logger.info(f"   TTS Provider: {self.tts.provider_name}")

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
        conversation,
        language: str = 'ar-SA',
        silence_threshold: float = 300,  # RMS threshold for silence
        interruption_threshold: float = 500,  # Higher threshold for interruption during playback
        silence_duration: float = 1.5,  # Seconds of silence before transcribing
        sample_rate: int = 16000,
        chunk_duration: float = 0.1,  # 100ms chunks
        min_audio_length: float = 0.5  # Minimum audio length in seconds
    ):
        """
        Stream audio from microphone and transcribe on pauses
        WITH INTERRUPTION SUPPORT - Can interrupt AI while speaking

        This creates an infinite loop that:
        1. Records audio from microphone
        2. Detects when user pauses (silence)
        3. Transcribes the recorded audio
        4. Gets AI response and plays it
        5. Monitors for interruptions while AI is speaking
        6. Repeats forever

        Args:
            conversation: ConversationManager instance
            language: Language code (ar-SA, en-US, etc.)
            silence_threshold: RMS threshold to detect silence when not playing
            interruption_threshold: RMS threshold to detect user speaking during AI playback
            silence_duration: How long to wait in silence before transcribing
            sample_rate: Audio sample rate (16000 recommended)
            chunk_duration: How often to check for audio (seconds)
            min_audio_length: Minimum audio length to transcribe (seconds)

        Example:
            stt = PhoneCallSTT()
            await stt.stream_from_microphone(conversation, language='en-US')
            # Now speak into your microphone!
            # You can interrupt the AI at any time by speaking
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

        logger.info("🎤 Starting microphone streaming WITH INTERRUPTION SUPPORT...")
        logger.info(f"   Language: {language}")
        logger.info(f"   Silence threshold: {silence_threshold}")
        logger.info(f"   Interruption threshold: {interruption_threshold}")
        logger.info(f"   Silence duration: {silence_duration}s")
        logger.info(f"   Sample rate: {sample_rate}Hz")
        logger.info(f"   Minimum audio length: {min_audio_length}s")
        logger.info("")
        logger.info("💡 TIP: You can interrupt the AI at any time by speaking!")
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
            first_message =  "... sure! "+conversation.first_message()
            # Synthesize response
            logger.info("⏳ Synthesizing AI response...")
            audio_bytes = await self.tts.synthesize(
                text=first_message,
                language=language
            )

            logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")

            # Play audio (can be interrupted)
            logger.info("🔊 Playing AI response (you can interrupt)...")
            self.audio_player.play(audio_bytes)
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

                    frames_recorded += 1

                    # Check if AI is currently speaking
                    ai_is_speaking = self.audio_player.is_playing

                    # Use different threshold based on whether AI is speaking
                    current_threshold = interruption_threshold if ai_is_speaking else silence_threshold

                    # Detect speech vs silence
                    if rms > current_threshold:
                        # User is speaking

                        # If AI is speaking, interrupt it!
                        if ai_is_speaking:
                            logger.info("⚠️  INTERRUPTION DETECTED!")
                            self.audio_player.stop()
                            # Clear audio buffer and start fresh
                            audio_buffer = []
                            silence_start = None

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
                                                logger.info(f"📝 USER: {transcript}")
                                                logger.info("="*60)
                                                logger.info("")

                                                # Get AI response
                                                ai_response = await conversation.handle_user_input(transcript)
                                                logger.info("")
                                                logger.info("=" * 60)
                                                logger.info(f"🤖 AI: {ai_response}")
                                                logger.info("=" * 60)
                                                logger.info("")

                                                # Synthesize response
                                                logger.info("⏳ Synthesizing AI response...")
                                                audio_bytes = await self.tts.synthesize(
                                                    text="... sure!  —  "+ai_response,
                                                    language=language
                                                )

                                                logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")

                                                # Play audio (can be interrupted)
                                                logger.info("🔊 Playing AI response (you can interrupt)...")
                                                self.audio_player.play(audio_bytes)

                                            except Exception as e:
                                                logger.error(f"❌ Error: {e}")
                                                import traceback
                                                traceback.print_exc()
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


async def example_microphone_streaming():
    """Example: Real-time microphone streaming with interruption support"""

    stt = PhoneCallSTT()

    print("\n🎤 Microphone Streaming Demo WITH INTERRUPTION")
    print("="*60)
    print("This will continuously listen to your microphone.")
    print("When you pause speaking, it will transcribe what you said.")
    print("You can INTERRUPT the AI at any time by speaking!")
    print("Press Ctrl+C to stop.")
    print("="*60)
    print()

    # Start streaming (infinite loop)
    await stt.stream_from_microphone(
        conversation=conversation,
        language='en-US',  # Change to 'ar-SA' for Arabic
        silence_threshold=300,  # Normal speech detection
        interruption_threshold=500,  # Higher threshold during AI speech
        silence_duration=1.5,  # 1.5 seconds of silence triggers transcription
        min_audio_length=0.5  # Minimum 0.5 seconds of audio to transcribe
    )


def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))


if __name__ == '__main__':
    import asyncio
    import sys

    business_phone = "+13434299992"  # Masrawy
    customer_phone = "+16476248506"
    random_string = generate_random_string(min_length=10, max_length=10)
    call_sid = f"hany_{random_string}"

    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    asyncio.run(conversation.initialize())

    print("🎯 Phone Call STT - Microphone Streaming Mode")
    print("🎯 WITH INTERRUPTION SUPPORT")
    print("=" * 60)

    asyncio.run(example_microphone_streaming())