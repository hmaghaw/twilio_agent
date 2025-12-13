"""
Real-Time Twilio Phone Call WebSocket Handler
Handles incoming phone calls via Twilio Media Streams
WITH INTERRUPTION SUPPORT - Can interrupt AI while speaking

Features:
- WebSocket connection to Twilio Media Streams
- Real-time audio streaming (mulaw 8kHz)
- Speech detection with pause/silence detection
- AI response generation
- Interruption support (user can interrupt AI)
- Audio playback through Twilio
"""

import os
import json
import base64
import asyncio
import logging
import wave
import io
import audioop
from typing import Optional, Dict
from datetime import datetime
import tempfile

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, PlainTextResponse
from dotenv import load_dotenv

from speach_to_text.stt_factory import get_stt_provider
from speach_to_text.tts_factory import get_tts_provider
from conversation_manager.conversation_manager import ConversationManager
from pydub import AudioSegment
# Load environment variables
load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()

# Global conversation store to share conversations between endpoints
conversation_store: Dict[str, ConversationManager] = {}


class TwilioAudioBuffer:
    """
    Handles Twilio audio format conversion and buffering
    Twilio uses mulaw 8kHz, we need to convert to linear PCM 16kHz for STT
    """

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.twilio_sample_rate = 8000  # Twilio uses 8kHz
        self.audio_buffer = []

    def add_mulaw_chunk(self, mulaw_data: bytes):
        """
        Add mulaw audio chunk and convert to linear PCM

        Args:
            mulaw_data: Audio data in mulaw format from Twilio
        """
        # Convert mulaw to linear PCM (16-bit)
        linear_data = audioop.ulaw2lin(mulaw_data, 2)

        # Resample from 8kHz to 16kHz if needed
        if self.sample_rate != self.twilio_sample_rate:
            linear_data, _ = audioop.ratecv(
                linear_data,
                2,  # sample width (16-bit)
                1,  # channels (mono)
                self.twilio_sample_rate,
                self.sample_rate,
                None
            )

        self.audio_buffer.append(linear_data)

    def get_audio_bytes(self) -> bytes:
        """Get combined audio buffer as bytes"""
        return b''.join(self.audio_buffer)

    def clear(self):
        """Clear the audio buffer"""
        self.audio_buffer = []

    def get_duration(self) -> float:
        """Get duration of buffered audio in seconds"""
        total_bytes = len(self.get_audio_bytes())
        # 16-bit = 2 bytes per sample
        total_samples = total_bytes / 2
        return total_samples / self.sample_rate


class InterruptibleTwilioPlayer:
    """
    Manages audio playback through Twilio WebSocket with interruption support
    """

    def __init__(self, websocket: WebSocket, stream_sid: str):
        self.websocket = websocket
        self.stream_sid = stream_sid
        self.is_playing = False
        self.should_stop = False
        self.playback_task = None

    async def play(self, audio_bytes: bytes, language: str = 'en-US'):
        """
        Play audio through Twilio WebSocket with quality verification

        Args:
            audio_bytes: Audio data (PCM 8kHz 16-bit mono from ElevenLabs, or MP3 fallback)
            language: Language code for logging
        """
        self.is_playing = True
        self.should_stop = False

        try:
            # Check if audio is already PCM 8kHz (from ElevenLabs pcm_8000 format)
            # or if it's MP3 that needs conversion

            # Try to detect format
            is_pcm = False

            # Simple heuristic: PCM won't have MP3 header bytes
            # MP3 starts with 0xFF 0xFB or ID3 tag
            if len(audio_bytes) > 4:
                if audio_bytes[0:2] == b'\xff\xfb' or audio_bytes[0:3] == b'ID3':
                    # It's MP3
                    is_pcm = False
                    logger.info("📻 Detected MP3 format - will convert")
                else:
                    # Assume it's PCM
                    is_pcm = True
                    logger.info("📻 Detected PCM format - direct conversion")

            if is_pcm:
                # Direct PCM 8kHz → mulaw (no resampling!)
                mulaw_data = await self._convert_pcm_to_mulaw(audio_bytes)
            else:
                # MP3 → PCM 8kHz → mulaw (with resampling)
                mulaw_data = await self._convert_to_mulaw(audio_bytes)

            if len(mulaw_data) == 0:
                logger.error("❌ No mulaw data to send!")
                return

            # Calculate expected playback duration
            expected_duration = len(mulaw_data) / 8000.0
            logger.info(f"📻 Ready to send: {len(mulaw_data)} bytes ({expected_duration:.2f}s)")

            # Send audio in chunks to Twilio
            chunk_size = 800  # 20ms of audio at 8kHz = 160 bytes
            total_chunks = (len(mulaw_data) + chunk_size - 1) // chunk_size

            logger.info(f"📤 Sending {total_chunks} chunks...")

            chunks_sent = 0
            start_time = asyncio.get_event_loop().time()

            for i in range(0, len(mulaw_data), chunk_size):
                if self.should_stop:
                    logger.info(f"🛑 Playback interrupted after {chunks_sent}/{total_chunks} chunks")
                    # Send clear message to stop audio
                    await self._send_clear()
                    break

                chunk = mulaw_data[i:i + chunk_size]

                # Pad last chunk if necessary (Twilio expects consistent chunk sizes)
                if len(chunk) < chunk_size:
                    padding_needed = chunk_size - len(chunk)
                    # Pad with mulaw silence (0xFF)
                    chunk = chunk + bytes([0xFF] * padding_needed)
                    logger.debug(f"   Padded last chunk with {padding_needed} bytes")

                # Send media message to Twilio
                message = {
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {
                        "payload": base64.b64encode(chunk).decode('utf-8')
                    }
                }

                try:
                    await self.websocket.send_json(message)
                    chunks_sent += 1
                except Exception as e:
                    logger.error(f"❌ Failed to send chunk {chunks_sent}: {e}")
                    break

                # CRITICAL: Maintain real-time pacing
                # Wait exactly 20ms between chunks to match playback speed
                await asyncio.sleep(0.020)  # 20ms = 0.020 seconds

            end_time = asyncio.get_event_loop().time()
            actual_send_time = end_time - start_time

            if not self.should_stop:
                logger.info(f"✅ Playback complete: {chunks_sent}/{total_chunks} chunks")
                logger.info(f"   Send time: {actual_send_time:.2f}s (expected: {expected_duration:.2f}s)")

                # Check if timing was correct
                ratio = actual_send_time / expected_duration if expected_duration > 0 else 0
                if abs(ratio - 1.0) > 0.1:  # More than 10% off
                    logger.warning(f"   ⚠️  Timing off: {ratio:.2f}x (should be ~1.0x)")
                else:
                    logger.info(f"   ✓ Timing good: {ratio:.2f}x real-time")

        except Exception as e:
            logger.error(f"❌ Playback error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.is_playing = False

    async def _convert_pcm_to_mulaw(self, pcm_data: bytes) -> bytes:
        """
        Convert PCM 8kHz 16-bit mono directly to mulaw (NO RESAMPLING!)
        This is used when ElevenLabs returns pcm_8000 format

        Args:
            pcm_data: Raw PCM audio data (8kHz, 16-bit, mono)

        Returns:
            mulaw encoded audio data
        """
        try:
            logger.info("🎵 Converting PCM 8kHz directly to mulaw (no resampling needed!)")
            logger.info(f"   Input PCM: {len(pcm_data)} bytes")

            # Calculate expected values
            duration = len(pcm_data) / (8000 * 2)  # 8kHz * 2 bytes per sample
            logger.info(f"   Duration: {duration:.3f}s")

            # Convert PCM to mulaw directly
            # PCM is already 8kHz 16-bit mono - perfect for Twilio!
            mulaw_data = audioop.lin2ulaw(pcm_data, 2)

            logger.info(f"   Output mulaw: {len(mulaw_data)} bytes")
            logger.info(f"   Expected: {len(pcm_data) // 2} bytes")

            # Verify
            if len(mulaw_data) != len(pcm_data) // 2:
                logger.warning(f"   ⚠️  Size mismatch! Got {len(mulaw_data)}, expected {len(pcm_data) // 2}")
            else:
                logger.info(f"   ✅ Size correct!")

            return mulaw_data

        except Exception as e:
            logger.error(f"❌ PCM to mulaw conversion error: {e}")
            import traceback
            traceback.print_exc()
            raise

    async def _convert_to_mulaw(self, audio_bytes: bytes) -> bytes:
        """
        Convert audio (MP3) to mulaw 8kHz for Twilio with high quality
        CRITICAL: Must ensure correct sample rate to avoid slow/fast playback

        Args:
            audio_bytes: Audio data in MP3 format

        Returns:
            mulaw encoded audio data
        """
        try:
            from pydub import AudioSegment

            # Load MP3
            audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")

            logger.info(f"🎵 Input audio: {audio.frame_rate}Hz, {audio.channels}ch, {audio.sample_width*8}bit, {len(audio)}ms")

            # CRITICAL: Convert to exact format Twilio expects
            # 1. Mono
            if audio.channels > 1:
                audio = audio.set_channels(1)
                logger.info("   ✓ Converted to mono")

            # 2. 16-bit sample width
            if audio.sample_width != 2:
                audio = audio.set_sample_width(2)
                logger.info("   ✓ Converted to 16-bit")

            # 3. CRITICAL: Resample to EXACTLY 8000 Hz
            # This is where the "underwater" effect comes from if wrong!
            if audio.frame_rate != 8000:
                original_rate = audio.frame_rate
                logger.info(f"   ⚠️  Resampling {original_rate}Hz → 8000Hz")

                # Use pydub's set_frame_rate which uses ffmpeg (high quality)
                audio = audio.set_frame_rate(8000)

                # Verify the conversion
                logger.info(f"   ✓ Resampled successfully to {audio.frame_rate}Hz")
            else:
                logger.info("   ✓ Already at 8000Hz")

            # 4. Normalize to -3dB to prevent clipping but maintain quality
            target_dBFS = -3.0
            change_in_dBFS = target_dBFS - audio.dBFS
            audio = audio.apply_gain(change_in_dBFS)
            logger.info(f"   ✓ Normalized to {target_dBFS}dBFS (adjusted by {change_in_dBFS:.1f}dB)")

            # Optional enhancements (uncomment if needed):

            # Remove frequencies phones can't reproduce
            # audio = audio.high_pass_filter(300)
            # audio = audio.low_pass_filter(3400)

            # Compress dynamic range for consistent volume
            # audio = audio.compress_dynamic_range(threshold=-20.0, ratio=3.0)

            # 5. Get raw PCM data
            pcm_data = audio.raw_data

            # Verify PCM data
            expected_bytes = int(8000 * 2 * (len(audio) / 1000.0))  # 8kHz * 2 bytes * duration
            logger.info(f"   PCM: {len(pcm_data)} bytes (expected ~{expected_bytes} bytes)")

            if abs(len(pcm_data) - expected_bytes) > expected_bytes * 0.1:
                logger.warning(f"   ⚠️  PCM size mismatch! Got {len(pcm_data)}, expected {expected_bytes}")

            # 6. Convert PCM to mulaw
            mulaw_data = audioop.lin2ulaw(pcm_data, 2)

            # Verify mulaw data
            expected_mulaw = expected_bytes // 2  # mulaw is 1 byte per sample
            logger.info(f"   Mulaw: {len(mulaw_data)} bytes (expected ~{expected_mulaw} bytes)")
            logger.info(f"   Duration: {len(mulaw_data) / 8000:.2f}s")

            # Final verification
            if len(mulaw_data) == 0:
                logger.error("   ❌ CRITICAL: Empty mulaw data!")
                raise ValueError("Audio conversion produced empty output")

            return mulaw_data

        except Exception as e:
            logger.error(f"❌ Audio conversion error: {e}")
            import traceback
            traceback.print_exc()
            raise

    async def _send_clear(self):
        """Send clear message to stop current audio playback"""
        message = {
            "event": "clear",
            "streamSid": self.stream_sid
        }
        await self.websocket.send_json(message)

    def stop(self):
        """Stop audio playback immediately"""
        if self.is_playing:
            self.should_stop = True
            logger.info("⚠️  Stopping audio playback...")


class TwilioWebSocketHandler:
    """
    Main handler for Twilio WebSocket connection
    Manages the conversation flow with interruption support
    """

    def __init__(
        self,
        websocket: WebSocket,
        call_sid: str,
        business_phone: str,
        customer_phone: str,
        language: str = 'en-US'
    ):
        self.websocket = websocket
        self.call_sid = call_sid
        self.business_phone = business_phone
        self.customer_phone = customer_phone
        self.language = language

        # Initialize STT and TTS
        stt_engine = os.getenv("STT_ENGINE")
        tts_engine = os.getenv("TTS_ENGINE")

        self.stt = get_stt_provider(stt_engine)
        self.tts = get_tts_provider(tts_engine)

        # Audio processing
        self.audio_buffer = TwilioAudioBuffer(sample_rate=16000)
        self.stream_sid = None
        self.audio_player = None

        # Speech detection
        self.silence_threshold = 100  # RMS threshold for silence
        self.interruption_threshold = 200  # Higher threshold during playback
        self.silence_duration = 1.5  # Seconds of silence before transcribing
        self.min_audio_length = 0.5  # Minimum audio length in seconds

        # State tracking
        self.is_speaking = False
        self.silence_start = None
        self.last_audio_time = None

        # Conversation manager
        self.conversation = None

        logger.info(f"✅ TwilioWebSocketHandler initialized")
        logger.info(f"   Call SID: {call_sid}")
        logger.info(f"   STT Provider: {self.stt.provider_name}")
        logger.info(f"   TTS Provider: {self.tts.provider_name}")
        logger.info(f"   Language: {language}")

    async def handle_connection(self):
        """
        Main WebSocket connection handler
        Processes incoming Twilio messages and manages conversation flow
        """
        has_seen_media = False

        try:
            logger.info("📞 WebSocket connection established")

            # Verify conversation is set
            if not self.conversation:
                logger.error("❌ No conversation provided to handler")
                raise ValueError("Conversation must be set before handling connection")

            # Don't send greeting yet - wait for 'start' event

            # Main message loop
            while True:
                try:
                    # Receive message from Twilio
                    message = await self.websocket.receive_text()
                    data = json.loads(message)
                    event = data.get('event')

                    if event == 'connected':
                        logger.info("📡 Connected event received")
                        logger.debug(f"   Message: {message}")

                    elif event == 'start':
                        logger.info("🎬 Start event received")
                        logger.debug(f"   Message: {message}")
                        await self._handle_start(data)

                        # Send initial greeting after start
                        await self._send_initial_greeting()

                    elif event == 'media':
                        if not has_seen_media:
                            logger.info("🎵 First media message received")
                            logger.debug(f"   Message: {message}")
                            logger.info("📝 Additional media messages will be suppressed in logs...")
                            has_seen_media = True

                        await self._handle_media(data)

                    elif event == 'stop':
                        logger.info("🛑 Stop event received")
                        logger.debug(f"   Message: {message}")
                        await self._handle_stop(data)
                        break

                    elif event == 'closed':
                        logger.info("🔒 Closed event received")
                        logger.debug(f"   Message: {message}")
                        break

                    else:
                        logger.warning(f"⚠️  Unknown event type: {event}")
                        logger.debug(f"   Message: {message}")

                    # Check for silence/pause after processing media
                    if event == 'media':
                        await self._check_for_pause()

                except WebSocketDisconnect:
                    logger.info("📞 WebSocket disconnected")
                    break
                except json.JSONDecodeError as e:
                    logger.error(f"❌ JSON decode error: {e}")
                    logger.debug(f"   Raw message: {message}")
                    continue
                except Exception as e:
                    logger.error(f"❌ Error processing message: {e}")
                    import traceback
                    traceback.print_exc()
                    continue

        except Exception as e:
            logger.error(f"❌ Error in WebSocket handler: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await self._cleanup()

    async def _handle_start(self, data: dict):
        """Handle stream start event"""
        start_data = data.get('start', {})
        self.stream_sid = start_data.get('streamSid')

        # Extract additional metadata
        account_sid = start_data.get('accountSid')
        call_sid = start_data.get('callSid')
        media_format = start_data.get('mediaFormat', {})

        logger.info(f"📡 Stream started:")
        logger.info(f"   Stream SID: {self.stream_sid}")
        logger.info(f"   Account SID: {account_sid}")
        logger.info(f"   Call SID: {call_sid}")
        logger.info(f"   Media Format: {media_format}")

        # Initialize audio player now that we have stream_sid
        self.audio_player = InterruptibleTwilioPlayer(
            self.websocket,
            self.stream_sid
        )

    async def _handle_media(self, data: dict):
        """Handle incoming audio media"""
        # Extract audio payload from media event
        media_data = data.get('media', {})
        payload = media_data.get('payload')

        if not payload:
            return

        # Decode base64
        audio_data = base64.b64decode(payload)

        # Add to buffer
        self.audio_buffer.add_mulaw_chunk(audio_data)

        # Calculate audio energy (volume) for speech detection
        rms = self._calculate_rms(audio_data)

        # Track last audio time
        self.last_audio_time = asyncio.get_event_loop().time()

        # Check if AI is speaking
        ai_is_speaking = self.audio_player and self.audio_player.is_playing

        # Use different threshold based on AI state
        current_threshold = (
            self.interruption_threshold if ai_is_speaking
            else self.silence_threshold
        )

        # Detect speech vs silence
        if rms > current_threshold:
            # User is speaking

            # If AI is speaking, interrupt it!
            if ai_is_speaking:
                logger.info("⚠️  INTERRUPTION DETECTED!")
                self.audio_player.stop()
                # Clear buffer and start fresh
                self.audio_buffer.clear()
                self.silence_start = None

            if not self.is_speaking:
                logger.info("🗣️  Speaking detected...")
                self.is_speaking = True

            self.silence_start = None
        else:
            # Silence detected
            if self.is_speaking and self.silence_start is None:
                self.silence_start = asyncio.get_event_loop().time()

    async def _check_for_pause(self):
        """Check if user has paused speaking (silence detection)"""
        if not self.is_speaking or self.silence_start is None:
            return

        current_time = asyncio.get_event_loop().time()
        silence_time = current_time - self.silence_start

        if silence_time >= self.silence_duration:
            # Pause detected - transcribe!
            audio_duration = self.audio_buffer.get_duration()

            if audio_duration >= self.min_audio_length:
                logger.info(f"⏸️  Pause detected ({silence_time:.1f}s)")
                logger.info(f"🎵 Audio length: {audio_duration:.1f}s")
                logger.info("🔄 Transcribing...")

                await self._process_audio()
            else:
                logger.info(f"⏭️  Audio too short ({audio_duration:.1f}s), skipping...")

            # Reset state
            self.audio_buffer.clear()
            self.is_speaking = False
            self.silence_start = None

            logger.info("🎤 Ready for next input...")

    async def _process_audio(self):
        """Process buffered audio: transcribe, get AI response, and play"""
        try:
            # Get audio bytes
            audio_bytes = self.audio_buffer.get_audio_bytes()

            # Transcribe
            transcript = await self._transcribe_audio(audio_bytes)

            if not transcript or transcript.strip() == "":
                logger.info("⚠️  Empty transcript, skipping...")
                return

            # Log user input
            logger.info("")
            logger.info("=" * 60)
            logger.info(f"📝 USER: {transcript}")
            logger.info("=" * 60)
            logger.info("")

            # Get AI response
            ai_response = await self.conversation.handle_user_input(transcript)

            logger.info("")
            logger.info("=" * 60)
            logger.info(f"🤖 AI: {ai_response}")
            logger.info("=" * 60)
            logger.info("")

            # Synthesize and play response
            await self._speak_response(ai_response)

        except Exception as e:
            logger.error(f"❌ Error processing audio: {e}")
            import traceback
            traceback.print_exc()

    async def _transcribe_audio(self, audio_bytes: bytes) -> str:
        """
        Transcribe audio buffer

        Args:
            audio_bytes: Raw PCM audio data (16-bit, 16kHz, mono)

        Returns:
            Transcribed text
        """
        # Create temporary WAV file
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as f:
            temp_path = f.name

        try:
            # Write to WAV file
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(1)  # Mono
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(16000)  # 16kHz
                wf.writeframes(audio_bytes)

            # Transcribe
            transcript = await self.stt.transcribe_file(temp_path, self.language)
            return transcript

        finally:
            # Cleanup
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    import io
    from pydub import AudioSegment

    def mp3_to_twilio_pcm(self, mp3_bytes, output_path=None):
        """
        Convert MP3 bytes to Twilio-compatible PCM16 8kHz mono audio.
        Optionally save to a WAV file if output_path is provided.
        Returns: PCM16 raw bytes (ready for Twilio streaming)
        """
        # 1️⃣ Decode MP3
        audio = AudioSegment.from_file(io.BytesIO(mp3_bytes), format="mp3")

        # 2️⃣ Convert to mono (preserves intelligibility)
        audio = audio.set_channels(1)

        # 3️⃣ Normalize loudness BEFORE resampling
        target_dBFS = -14.0
        change = target_dBFS - audio.dBFS
        audio = audio.apply_gain(change)

        # 4️⃣ Export to in-memory buffer with filters + resampling
        buffer = io.BytesIO()
        audio.export(buffer, format="wav", parameters=[
            "-af", "highpass=f=100,equalizer=f=3000:t=q:w=1:g=4,aresample=resampler=soxr:precision=28",
            "-ar", "8000",
            "-ac", "1",
            "-acodec", "pcm_s16le"
        ])
        buffer.seek(0)

        # 5️⃣ Re-import from memory to get PCM16 8kHz mono
        processed = AudioSegment.from_file(buffer, format="wav")

        # 6️⃣ Optionally save to disk
        if output_path:
            processed.export(output_path, format="wav")
            print(f"✅ Saved Twilio-ready WAV: {output_path}")

        # 7️⃣ Return PCM16 raw bytes for Twilio streaming
        return processed.raw_data

    async def _speak_response(self, text: str):
        """
        Synthesize and play AI response with optimized quality

        Args:
            text: Text to speak
        """
        try:
            # Add natural pause prefix
            text_with_pause =  text

            # Synthesize with quality logging
            logger.info("⏳ Synthesizing AI response...")
            logger.info(f"   Text length: {len(text_with_pause)} chars")

            mp3_audio_bytes = await self.tts.synthesize(
                text=text_with_pause,
                language=self.language
            )
            audio_bytes = self.mp3_to_twilio_pcm(mp3_audio_bytes)
            logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")
            logger.info(f"   Rate: {len(audio_bytes) / len(text_with_pause):.1f} bytes/char")

            # Play through Twilio (can be interrupted)
            logger.info("🔊 Playing AI response (can be interrupted)...")
            await self.audio_player.play(audio_bytes, self.language)

        except Exception as e:
            logger.error(f"❌ Error speaking response: {e}")
            import traceback
            traceback.print_exc()

    async def _send_initial_greeting(self):
        """Send initial greeting message"""
        try:
            # Wait for stream to be ready
            await asyncio.sleep(1.0)

            if not self.audio_player:
                logger.warning("⚠️  Audio player not ready, skipping greeting")
                return

            # Get first message from conversation
            first_message = self.conversation.first_message()

            logger.info(f"👋 Sending greeting: {first_message}")

            # Synthesize and play
            await self._speak_response(first_message)

        except Exception as e:
            logger.error(f"❌ Error sending greeting: {e}")

    async def _handle_stop(self, data: dict):
        """Handle stream stop event"""
        stop_data = data.get('stop', {})
        logger.info("📞 Stream stopped")
        if stop_data:
            logger.info(f"   Stop data: {stop_data}")

    def _calculate_rms(self, audio_data: bytes) -> float:
        """
        Calculate RMS (Root Mean Square) energy of audio
        Used for speech detection

        Args:
            audio_data: Raw audio bytes (mulaw format)

        Returns:
            RMS value
        """
        try:
            # Convert mulaw to linear
            linear_data = audioop.ulaw2lin(audio_data, 2)

            # Calculate RMS
            rms = audioop.rms(linear_data, 2)
            return rms

        except Exception as e:
            return 0

    async def _cleanup(self):
        """Cleanup resources"""
        logger.info("🧹 Cleaning up...")

        if self.audio_player and self.audio_player.is_playing:
            self.audio_player.stop()


# FastAPI Routes

@app.get("/")
async def root():
    """Health check endpoint"""
    return {"status": "ok", "service": "Twilio WebSocket Handler"}

@app.api_route("/call-events", methods=["GET", "POST"], response_class=PlainTextResponse)
async def call_events(request: Request):
    """Handle Twilio call status events like 'completed' (hangup)"""
    try:
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        call_status = form_data.get("CallStatus")
        duration = form_data.get("CallDuration", "0")
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        direction = form_data.get('Direction')
        timestamp = form_data.get('Timestamp')

        logger.info(f"📞 Call ended - SID: {call_sid}, Status: {call_status}, Duration: {duration} sec")

        # Get conversation from store or create new one
        if call_sid in conversation_store:
            conversation = conversation_store[call_sid]
        else:
            conversation = ConversationManager(
                call_sid=call_sid,
                business_phone=business_phone,
                customer_phone=customer_phone
            )

        # MATCHES CLI: conversation.sync_redis_with_db(timestamp)
        conversation.sync_redis_with_db(timestamp, call_status, duration, direction)

        # Clean up from store
        if call_sid in conversation_store:
            del conversation_store[call_sid]

        return PlainTextResponse("OK")
    except Exception as e:
        logger.error(f"❌ Error in /call-events: {str(e)}", exc_info=True)
        return PlainTextResponse("Error", status_code=500)

@app.api_route("/voice", methods=["GET", "POST"])
async def voice_webhook(request: Request):
    """
    Twilio voice webhook - returns TwiML to connect to WebSocket
    """
    from_number = (await request.form()).get('From', 'unknown')
    to_number = (await request.form()).get('To', 'unknown')
    call_sid = (await request.form()).get('CallSid', 'unknown')

    logger.info(f"📞 Incoming call: {from_number} -> {to_number}")
    logger.info(f"   Call SID: {call_sid}")

    # Create and initialize conversation if not exists
    if call_sid not in conversation_store:
        logger.info(f"🆕 Creating new conversation for call: {call_sid}")
        conversation = ConversationManager(
            call_sid=call_sid,
            business_phone=to_number,
            customer_phone=from_number
        )
        # Initialize the conversation asynchronously
        await conversation.initialize()
        conversation_store[call_sid] = conversation
        logger.info(f"✅ Conversation initialized and stored")
    else:
        logger.info(f"♻️  Reusing existing conversation for call: {call_sid}")

    # Determine WebSocket URL
    TWILIO_WEBSOCKET_URL = os.getenv("TWILIO_WEBSOCKET_URL","twilio-websocket.polydial.com")
    ws_url = os.getenv("WEBSOCKET_URL", f"wss://{TWILIO_WEBSOCKET_URL}/ws")

    # Append call parameters to WebSocket URL
    from urllib.parse import urlencode
    params = {
        'call_sid': call_sid,
        'from_number': from_number,
        'to_number': to_number
    }

    # Build URL with encoded parameters
    #ws_url_with_params = f"{ws_url}?{urlencode(params)}"
    ws_url_with_params = f"{ws_url}"

    logger.info("=" * 70)
    logger.info("🔗 WebSocket URL Details:")
    logger.info(f"   Base URL: {ws_url}")
    logger.info(f"   Parameters: {params}")
    logger.info(f"   Encoded params: {urlencode(params)}")
    logger.info(f"   Full URL: {ws_url_with_params}")
    logger.info("=" * 70)

    # Build TwiML response
    # IMPORTANT: Do NOT use html.escape() here - it breaks query strings
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url_with_params}" />
    </Connect>
</Response>"""

    logger.info("📤 TwiML Response:")
    logger.info(twiml)
    logger.info("=" * 70)

    return Response(content=twiml, media_type="application/xml")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for Twilio Media Streams
    """
    await websocket.accept()

    logger.info("🔌 WebSocket connection accepted")

    # Debug: Log raw query information
    logger.info("=" * 70)
    logger.info("📥 WebSocket Connection Details:")
    logger.info(f"   Full URL: {websocket.url}")
    logger.info(f"   Path: {websocket.url.path}")
    logger.info(f"   Raw query string: {websocket.url.query}")
    logger.info(f"   Query params dict: {dict(websocket.query_params)}")
    logger.info("=" * 70)

    # Extract call parameters from query string
    query_params = websocket.query_params
    call_sid = query_params.get('call_sid', 'Call-123')
    customer_phone = query_params.get('from_number', '+16476248506')
    business_phone = query_params.get('to_number', os.getenv("BUSINESS_PHONE", "+13433144448"))

    logger.info(f"📋 Extracted Call Parameters:")
    logger.info(f"   Call SID: {call_sid}")
    logger.info(f"   From (Customer): {customer_phone}")
    logger.info(f"   To (Business): {business_phone}")

    # Retrieve the pre-initialized conversation from store
    conversation = conversation_store.get(call_sid)

    if not conversation:
        logger.warning(f"⚠️  No conversation found for call_sid: {call_sid}")
        logger.info(f"🆕 Creating new conversation in WebSocket endpoint")
        conversation = ConversationManager(
            call_sid=call_sid,
            business_phone=business_phone,
            customer_phone=customer_phone
        )
        await conversation.initialize()
        conversation_store[call_sid] = conversation
    else:
        logger.info(f"✅ Retrieved conversation from store")

    # Get language from environment
    language = os.getenv("LANGUAGE", "en-US")

    # Create handler
    handler = TwilioWebSocketHandler(
        websocket=websocket,
        call_sid=call_sid,
        business_phone=business_phone,
        customer_phone=customer_phone,
        language=language
    )

    # Pass the conversation to the handler
    handler.conversation = conversation

    logger.info("=" * 70)

    # Handle connection
    await handler.handle_connection()

    # Cleanup: Remove conversation from store after call ends
    if call_sid in conversation_store:
        logger.info(f"🧹 Removing conversation from store: {call_sid}")
        del conversation_store[call_sid]


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))

    logger.info("🚀 Starting Twilio WebSocket Handler")
    logger.info(f"   Port: {port}")
    logger.info(f"   WebSocket endpoint: ws://localhost:{port}/ws")
    logger.info(f"   Voice webhook: http://localhost:{port}/voice")

    uvicorn.run(app, host="0.0.0.0", port=port)