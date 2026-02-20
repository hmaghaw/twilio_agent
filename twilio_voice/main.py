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
- Hany Elgaml
"""
import re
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

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, PlainTextResponse, JSONResponse
from dotenv import load_dotenv

from speach_to_text.stt_factory import get_stt_provider
from speach_to_text.tts_factory import get_tts_provider
from conversation_manager.conversation_manager import ConversationManager
#from conversation_manager.multi_provider_ai_client import get_ai_client
from pydub import AudioSegment

import time
from functools import wraps
from collections import defaultdict

# Performance tracking
performance_stats = defaultdict(list)


def track_performance(func_name=None):
    """Decorator to track function execution time"""

    def decorator(func):
        name = func_name or func.__name__

        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = await func(*args, **kwargs)
                return result
            finally:
                duration = (time.perf_counter() - start) * 1000  # Convert to ms
                performance_stats[name].append(duration)
                logger.info(f"⏱️  [{name}] took {duration:.2f}ms")

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                return result
            finally:
                duration = (time.perf_counter() - start) * 1000
                performance_stats[name].append(duration)
                logger.info(f"⏱️  [{name}] took {duration:.2f}ms")

        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper

    return decorator

def print_performance_stats():
    """Print aggregated performance statistics"""
    logger.info("=" * 80)
    logger.info("📊 PERFORMANCE STATISTICS")
    logger.info("=" * 80)

    for func_name, durations in sorted(performance_stats.items()):
        if not durations:
            continue

        avg = sum(durations) / len(durations)
        min_time = min(durations)
        max_time = max(durations)
        total = sum(durations)
        count = len(durations)

        logger.info(
            f"{func_name:30} | Calls: {count:4} | Avg: {avg:7.2f}ms | Min: {min_time:7.2f}ms | Max: {max_time:7.2f}ms | Total: {total:9.2f}ms")

    logger.info("=" * 80)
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

    @track_performance("get_audio_bytes")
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
        self.playback_task: Optional[asyncio.Task] = None

    async def play(self, audio_bytes: bytes, language: str = 'en-US'):
        """
        Play audio through Twilio WebSocket with quality verification
        This method can be cancelled mid-playback
        """
        # Store the current task so it can be cancelled
        self.playback_task = asyncio.current_task()

        logger.info(f"🔍 [PLAY] Setting is_playing = True (was {self.is_playing})")
        self.is_playing = True
        self.should_stop = False
        logger.info(f"🔍 [PLAY] is_playing is now: {self.is_playing}")
        logger.info(f"🔍 [PLAY] self = {id(self)}")

        try:
            # Detect format and convert
            is_pcm = False
            if len(audio_bytes) > 4:
                if audio_bytes[0:2] == b'\xff\xfb' or audio_bytes[0:3] == b'ID3':
                    is_pcm = False
                    logger.info("📻 Detected MP3 format - will convert")
                else:
                    is_pcm = True
                    logger.info("📻 Detected PCM format - direct conversion")
            mulaw_data = audio_bytes
            # if is_pcm:
            #     mulaw_data = await self._convert_pcm_to_mulaw(audio_bytes)
            # else:
            #     mulaw_data = await self._convert_to_mulaw(audio_bytes)

            if len(mulaw_data) == 0:
                logger.error("❌ No mulaw data to send!")
                return

            expected_duration = len(mulaw_data) / 8000.0
            logger.info(f"📻 Ready to send: {len(mulaw_data)} bytes ({expected_duration:.2f}s)")
            logger.info(f"🔍 [PLAY] Before loop: is_playing = {self.is_playing}")

            chunk_size = 160  # 20ms at 8kHz
            total_chunks = (len(mulaw_data) + chunk_size - 1) // chunk_size

            logger.info(f"📤 Sending {total_chunks} chunks...")

            chunks_sent = 0
            start_time = asyncio.get_event_loop().time()
            expected_time_per_chunk = 0.020  # 20ms per chunk

            for i in range(0, len(mulaw_data), chunk_size):
                # Check stop flag FIRST
                if self.should_stop:
                    logger.info(f"🛑 Playback STOPPED after {chunks_sent}/{total_chunks} chunks")
                    logger.info(f"   should_stop was True at chunk {chunks_sent}")
                    await self._send_clear()
                    return  # Exit cleanly

                chunk = mulaw_data[i:i + chunk_size]

                if len(chunk) < chunk_size:
                    chunk = chunk + bytes([0xFF] * (chunk_size - len(chunk)))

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

                    # 🔍 DEBUG: Log every 100 chunks
                    if chunks_sent % 100 == 0:
                        elapsed = asyncio.get_event_loop().time() - start_time
                        logger.info(
                            f"   Sent {chunks_sent}/{total_chunks} chunks ({elapsed:.1f}s elapsed, should_stop={self.should_stop}, is_playing={self.is_playing})")

                except Exception as e:
                    logger.error(f"❌ Failed to send chunk {chunks_sent}: {e}")
                    break

                # Check stop flag AGAIN
                if self.should_stop:
                    logger.info(f"🛑 Playback STOPPED after {chunks_sent}/{total_chunks} chunks")
                    logger.info(f"   should_stop was True after sending chunk {chunks_sent}")
                    await self._send_clear()
                    return  # Exit cleanly

                # ⚠️ CRITICAL: Time-based pacing to ensure real-time playback
                expected_time = start_time + (chunks_sent * expected_time_per_chunk)
                current_time = asyncio.get_event_loop().time()
                sleep_time = expected_time - current_time

                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)
                else:
                    # We're behind schedule, yield control anyway
                    await asyncio.sleep(0)

            end_time = asyncio.get_event_loop().time()
            actual_send_time = end_time - start_time

            if not self.should_stop:
                logger.info(f"✅ Playback complete: {chunks_sent}/{total_chunks} chunks")
                logger.info(f"   Send time: {actual_send_time:.2f}s (expected: {expected_duration:.2f}s)")

                # Verify timing
                timing_ratio = actual_send_time / expected_duration if expected_duration > 0 else 0
                if timing_ratio < 0.5:
                    logger.error(f"   ❌ CRITICAL: Audio sent too fast! Ratio: {timing_ratio:.2f}x")
                elif timing_ratio > 1.2:
                    logger.warning(f"   ⚠️  Audio sent slower than expected. Ratio: {timing_ratio:.2f}x")
                else:
                    logger.info(f"   ✅ Timing good: {timing_ratio:.2f}x real-time")

                # ⚠️⚠️⚠️ CRITICAL: Keep is_playing=True during buffer drain
                logger.info(f"🔍 [PLAY] Entering buffer drain: is_playing = {self.is_playing}")
                logger.info(f"   Waiting for Twilio buffer to drain (still interruptible)...")

                buffer_drain_time = 1.0
                check_interval = 0.1
                elapsed = 0

                while elapsed < buffer_drain_time and not self.should_stop:
                    logger.info(
                        f"   🔍 Buffer drain: {elapsed:.1f}s, is_playing={self.is_playing}, should_stop={self.should_stop}")
                    await asyncio.sleep(check_interval)
                    elapsed += check_interval

                if self.should_stop:
                    logger.info("🛑 Interrupted during buffer drain!")
                    await self._send_clear()
                    return

        except asyncio.CancelledError:
            logger.info("🛑 Playback task CANCELLED via exception")
            await self._send_clear()

        except Exception as e:
            logger.error(f"❌ Playback error: {e}")
            import traceback
            traceback.print_exc()

        finally:
            logger.info(f"🔍 [PLAY] FINALLY block: is_playing = {self.is_playing}, setting to False")
            self.is_playing = False
            self.playback_task = None
            logger.info("✅ is_playing set to False")

    async def _convert_pcm_to_mulaw(self, pcm_data: bytes) -> bytes:
        """Convert PCM 8kHz 16-bit mono directly to mulaw"""
        try:
            logger.info("🎵 Converting PCM 8kHz directly to mulaw")
            mulaw_data = audioop.lin2ulaw(pcm_data, 2)
            logger.info(f"   Output mulaw: {len(mulaw_data)} bytes")
            return mulaw_data
        except Exception as e:
            logger.error(f"❌ PCM to mulaw conversion error: {e}")
            raise

    async def _convert_to_mulaw(self, audio_bytes: bytes) -> bytes:
        """Convert audio (MP3) to mulaw 8kHz for Twilio"""
        try:
            from pydub import AudioSegment

            audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")
            logger.info(f"🎵 Input audio: {audio.frame_rate}Hz, {audio.channels}ch")

            if audio.channels > 1:
                audio = audio.set_channels(1)
            if audio.sample_width != 2:
                audio = audio.set_sample_width(2)
            if audio.frame_rate != 8000:
                audio = audio.set_frame_rate(8000)

            target_dBFS = -3.0
            change_in_dBFS = target_dBFS - audio.dBFS
            audio = audio.apply_gain(change_in_dBFS)

            pcm_data = audio.raw_data
            mulaw_data = audioop.lin2ulaw(pcm_data, 2)

            logger.info(f"   Mulaw: {len(mulaw_data)} bytes ({len(mulaw_data) / 8000:.2f}s)")
            return mulaw_data

        except Exception as e:
            logger.error(f"❌ Audio conversion error: {e}")
            raise

    async def _send_clear(self):
        """Send clear message to stop current audio playback in Twilio"""
        try:
            message = {
                "event": "clear",
                "streamSid": self.stream_sid
            }
            await self.websocket.send_json(message)
            logger.info("📤 Sent CLEAR event to Twilio")
        except Exception as e:
            logger.error(f"❌ Failed to send clear: {e}")

    def stop(self):
        """Stop audio playback immediately"""
        if self.is_playing:
            logger.info("🛑 STOPPING audio playback NOW...")
            self.should_stop = True

            # Cancel the playback task if it exists
            if self.playback_task and not self.playback_task.done():
                logger.info("🛑 Cancelling playback task...")
                self.playback_task.cancel()

class TwilioWebSocketHandler:
    """
    Main handler for Twilio WebSocket connection
    Manages the conversation flow with interruption support
    """

    def __init__(
        self,
        websocket: WebSocket,
        language: str = 'en-US'
    ):
        self.websocket = websocket
        self.call_sid = None
        self.business_phone = None
        self.customer_phone = None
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
        self.silence_duration = 0.8  # Seconds of silence before transcribing
        self.min_audio_length = 0.25  # Minimum audio length in seconds

        # State tracking
        self.is_speaking = False
        self.silence_start = None
        self.last_audio_time = None

        # Conversation manager
        self.conversation = None

        # Interruption handling
        self.last_interruption_time = None
        self.interruption_cooldown = 0.3  # Prevent multiple rapid interruptions

        # Interruption handling - require sustained speech
        self.interruption_start_time = None  # When potential interruption started
        self.interruption_threshold = 300  # Higher threshold during playback
        self.interruption_min_duration = 0.4  # Require 400ms of sustained speech
        self.interruption_cooldown_period = 0.8  # Don't interrupt in first 0.8s of AI
        self.playback_start_time = None


        self.current_playback_task = None
        # Processing state
        self.is_processing = False  # NEW: Prevent concurrent processing
        logger.info(f"✅ TwilioWebSocketHandler initialized")
        logger.info(f"   STT Provider: {self.stt.provider_name}")
        logger.info(f"   TTS Provider: {self.tts.provider_name}")
        logger.info(f"   Language: {language}")

    async def close_connection(self, code: int = 1000, reason: str = "Normal closure"):
        """
        Manually close the WebSocket connection

        Args:
            code: WebSocket close code (1000 = normal, 1001 = going away, etc.)
            reason: Human-readable reason for closing
        """
        # try:
        logger.info(f"🔌 Closing connection: {reason} (code: {code})")

        # Send any final messages if needed
        if code == 1000:  # Normal closure
            try:
                await self.websocket.send_json({
                    'event': 'disconnect',
                    'reason': reason
                })
            except:
                pass

        # Close the WebSocket
        await self.websocket.close(code=code, reason=reason)

        # Trigger cleanup
        await self._cleanup()
        print_performance_stats()

        # except Exception as e:
        #     logger.error(f"❌ Error closing connection: {e}")

    async def conversation_loop(self):
        """
        Main WebSocket connection handler
        Processes incoming Twilio messages and manages conversation flow
        """
        has_seen_media = False

        try:
            logger.info("📞 WebSocket connection established")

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
                        self.business_phone = data['start']['customParameters']['to_number']
                        self.customer_phone = data['start']['customParameters']['from_number']
                        self.call_sid = data['start']['customParameters']['call_sid']

                        conversation = conversation_store.get(self.call_sid)
                        if not conversation:
                            logger.warning(f"⚠️  No conversation found for call_sid: {self.call_sid}")
                            logger.info(f"🆕 Creating new conversation in WebSocket endpoint")
                            conversation = ConversationManager(
                                call_sid=self.call_sid,
                                business_phone=self.business_phone,
                                customer_phone=self.customer_phone
                            )
                            await conversation.initialize()
                            # conversation.client = get_ai_client(conversation.system_prompt, conversation.mcp_tools,
                            #                                     conversation.mcp_session_id)
                            conversation_store[self.call_sid] = conversation
                        else:
                            logger.info(f"✅ Retrieved conversation from store")

                        self.conversation = conversation

                        await self._handle_start(data)

                        # Send initial greeting after start
                        await self._send_initial_greeting()

                    elif event == 'media':
                        # here is all the conversation happens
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
                        await self.close_connection(code=1000, reason="Call ended")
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
                    await self._handle_stop(data)
                    await self.close_connection(code=1000, reason="Call ended")
                    break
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

    #@track_performance("handle_media")
    async def _handle_media(self, data: dict):
        """Handle incoming audio media with improved interruption handling"""
        media_data = data.get('media', {})
        payload = media_data.get('payload')

        if not payload:
            return

        try:
            audio_data = base64.b64decode(payload)
            rms = self._calculate_rms(audio_data)
            current_time = asyncio.get_event_loop().time()

            self.last_audio_time = current_time

            # Check if AI is speaking
            ai_is_speaking = self.audio_player and self.audio_player.is_playing

            current_threshold = (
                self.interruption_threshold if ai_is_speaking
                else self.silence_threshold
            )

            if rms > current_threshold:
                # User is speaking

                if ai_is_speaking:
                    # Check cooldown period (don't interrupt immediately after AI starts)
                    if self.playback_start_time:
                        elapsed = current_time - self.playback_start_time
                        if elapsed < self.interruption_cooldown_period:
                            logger.debug(f"   In cooldown: {elapsed:.2f}s < {self.interruption_cooldown_period}s")
                            return

                    # Start tracking interruption duration
                    if self.interruption_start_time is None:
                        self.interruption_start_time = current_time
                        logger.debug(f"   Potential interruption started...")
                        return

                    # Check if we've had sustained speech long enough
                    interruption_duration = current_time - self.interruption_start_time

                    if interruption_duration >= self.interruption_min_duration:
                        # Sustained speech confirmed - INTERRUPT!
                        logger.info(f"⚠️ INTERRUPTION CONFIRMED! ({interruption_duration:.2f}s of sustained speech)")

                        # Reset tracking
                        self.interruption_start_time = None

                        try:
                            # Stop the AI
                            self.audio_player.stop()
                            await asyncio.sleep(0.1)

                            # Clear buffers
                            self.audio_buffer.clear()
                            self.silence_start = None
                            self.is_speaking = False

                            logger.info("✅ AI stopped, buffers cleared, ready for user input")
                        except Exception as e:
                            logger.error(f"❌ Error during interruption: {e}")
                            import traceback
                            traceback.print_exc()

                        # Don't add this chunk - start fresh
                        return
                    else:
                        # Still building up to minimum duration
                        logger.debug(
                            f"   Interruption building: {interruption_duration:.2f}s / {self.interruption_min_duration}s")
                        return

                if not self.is_speaking:
                    logger.info("🗣️  Speaking detected...")
                    self.is_speaking = True

                self.audio_buffer.add_mulaw_chunk(audio_data)
                self.silence_start = None

            else:
                # Silence detected

                # Reset interruption tracking if silence during AI speech
                if ai_is_speaking and self.interruption_start_time is not None:
                    logger.debug(f"   Interruption cancelled (returned to silence)")
                    self.interruption_start_time = None

                # Only buffer audio if AI is NOT speaking
                if self.is_speaking and not ai_is_speaking:
                    self.audio_buffer.add_mulaw_chunk(audio_data)

                    if self.silence_start is None:
                        self.silence_start = current_time

        except Exception as e:
            logger.error(f"❌ Error in _handle_media: {e}")
            import traceback
            traceback.print_exc()

    #@track_performance("check_for_pause")
    async def _check_for_pause(self):
        """Check if user has paused speaking (silence detection)"""
        if not self.is_speaking or self.silence_start is None:
            return

        # ⚠️ NEW: Don't process audio if AI is currently speaking
        # This prevents queuing up user input during AI playback
        if self.audio_player and self.audio_player.is_playing:
            return  # Skip - AI is still talking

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

    #@track_performance("process_audio")
    async def _process_audio(self):
        """Process buffered audio: transcribe, get AI response, and play"""

        # Prevent concurrent processing
        if self.is_processing:
            logger.info("⚠️  Already processing audio, skipping...")
            return

        self.is_processing = True

        try:
            # with open("got_it.ulaw", "rb") as f:
            #     audio_bytes = f.read()
            #
            # message = {
            #     "event": "media",
            #     "streamSid": self.stream_sid,
            #     "media": {
            #         "payload": base64.b64encode(audio_bytes).decode('utf-8')
            #     }
            # }
            # await self.websocket.send_json(message)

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
            #ai_response = await self.conversation.handle_user_input(transcript)
            ai_response = await self.get_ai_response(transcript)

            logger.info("")
            logger.info("=" * 60)
            logger.info(f"🤖 AI: {ai_response}")
            logger.info("=" * 60)
            logger.info("")

            ai_response_audio = await self.synthesize(ai_response)
            await self._speak_response(ai_response_audio)

            # first_sentence, remaining = self.split_first_sentence(ai_response)
            # logger.info("=" * 60)
            # logger.info(f"🤖 First: {first_sentence}")
            # logger.info(f"🤖 Remaining: {remaining}")
            # logger.info("=" * 60)
            #
            #
            # first_sentence_audio = await self.synthesize(first_sentence)
            # remaining_audio = await self.synthesize(remaining)
            # # Synthesize and play response
            # await self._speak_response(first_sentence_audio)
            # #if len(remaining)>0:
            # await self._speak_response(remaining_audio)

        except Exception as e:
            logger.error(f"❌ Error processing audio: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.is_processing = False  # Always reset the flag

    def split_first_sentence(self, text: str):
        """
        Splits text into first sentence and the remaining text.
        Returns: (first_sentence, remaining_text)
        """
        if not text:
            return "", ""

        # Normalize whitespace
        text = text.strip()

        # Regex: first sentence ending with . ! or ?
        match = re.match(r"(.+?[.?])(\s+.*)?$", text, re.DOTALL)

        if not match:
            # No clear sentence ending
            return text, ""

        first_sentence = match.group(1).strip()
        remaining = (match.group(2) or "").strip()

        return first_sentence, remaining

    @track_performance("get_ai_response")
    async def get_ai_response(self, transcript):
        ai_response = await self.conversation.handle_user_input(transcript)
        return ai_response

    @track_performance("transcribe_audio")
    async def _transcribe_audio(self, audio_bytes: bytes) -> str:
        """
        Transcribe audio buffer

        Args:
            audio_bytes: Raw PCM audio data (16-bit, 16kHz, mono)

        Returns:
            Transcribed text
        """
        # Create temporary WAV file
        from io import BytesIO
        temp_path = BytesIO()
        # Write to WAV file
        with wave.open(temp_path, 'wb') as wf:
            wf.setnchannels(1)  # Mono
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(16000)  # 16kHz
            wf.writeframes(audio_bytes)

        # Transcribe
        transcript = await self.stt.transcribe_buffer(temp_path, self.language)
        return transcript



    import io
    from pydub import AudioSegment
    @track_performance("mp3_to_twilio_pcm")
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

    async def synthesize(self, text):
        try:
            logger.info("⏳ Synthesizing AI response...")

            audio_bytes = await self.tts.synthesize(
                text=text,
                language=self.language
            )
            #audio_bytes = self.mp3_to_twilio_pcm(mp3_audio_bytes)
            logger.info(f"✅ Synthesized {text} bytes")
            logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")
            return audio_bytes
        except Exception as e:
            logger.error(f"❌ Error in _speak_response: {e}")
            import traceback
            traceback.print_exc()


    @track_performance("speak_response")
    async def _speak_response(self, audio_bytes):
        """
        Synthesize and play AI response with interruption support
        """
        try:
            #audio_bytes = self.mp3_to_twilio_pcm(mp3_audio_bytes)
            logger.info(f"✅ Synthesized {len(audio_bytes)} bytes")

            # Play through Twilio (can be interrupted)
            logger.info("🔊 Playing AI response (INTERRUPTIBLE)...")

            # Track when playback starts for cooldown
            self.playback_start_time = asyncio.get_event_loop().time()

            # Reset interruption tracking
            self.interruption_start_time = None

            # Create background task
            playback_task = asyncio.create_task(
                self.audio_player.play(audio_bytes, self.language)
            )
            # ✅ THIS is the missing piece fo r sequential playback
            await playback_task

            self.current_playback_task = playback_task

        except Exception as e:
            logger.error(f"❌ Error in _speak_response: {e}")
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
            first_message_audio = await self.synthesize(first_message)
            # Synthesize and play
            await self._speak_response(first_message_audio)

        except Exception as e:
            logger.error(f"❌ Error sending greeting: {e}")

    async def _handle_stop(self, data: dict):
        """Handle stream stop event"""
        event=data['event']
        event_data = data.get(event, {})
        logger.info("📞 Stream stopped")
        if event_data:
            logger.info(f"   Stop data: {event_data}")
            if data[event]['callSid'] in conversation_store:
                del conversation_store[data[event]['callSid']]
            else:
                pass
                # The call ended before initialization
        else:
            print(data)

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
        """
        Cleanup resources when WebSocket connection ends
        """
        try:
            logger.info("🧹 Starting cleanup...")

            # # 1. Clean up conversation resources
            # if self.conversation:
            #     try:
            #         # Stop any ongoing audio processing
            #         if hasattr(self.conversation, 'audio_processor'):
            #             await self.conversation.audio_processor.stop()
            #
            #         # Close AI client connection if exists
            #         if hasattr(self.conversation, 'client'):
            #             await self.conversation.client.close()
            #
            #         # Close MCP session if exists
            #         if hasattr(self.conversation, 'mcp_session_id'):
            #             # Clean up MCP resources
            #             pass
            #
            #         logger.info("✅ Conversation resources cleaned up")
            #     except Exception as e:
            #         logger.error(f"❌ Error cleaning conversation resources: {e}")

            # 2. Remove conversation from store
            if self.call_sid and self.call_sid in conversation_store:
                del conversation_store[self.call_sid]
                logger.info(f"🗑️  Removed conversation {self.call_sid} from store")

            # 3. Close WebSocket connection gracefully
            try:
                if not self.websocket.client_state.DISCONNECTED:
                    await self.websocket.close(code=1000, reason="Normal closure")
                    logger.info("📞 WebSocket connection closed")
            except Exception as e:
                logger.error(f"❌ Error closing WebSocket: {e}")

            logger.info("✨ Cleanup completed")

        except Exception as e:
            logger.error(f"❌ Error during cleanup: {e}")
            import traceback
            traceback.print_exc()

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


from urllib.parse import quote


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
        await conversation.initialize()
        conversation_store[call_sid] = conversation
        logger.info(f"✅ Conversation initialized and stored")
    else:
        logger.info(f"♻️  Reusing existing conversation for call: {call_sid}")

    # Determine WebSocket URL
    TWILIO_WEBSOCKET_URL = os.getenv("TWILIO_WEBSOCKET_URL", "twilio-websocket.polydial.com")
    ws_url = f"wss://{TWILIO_WEBSOCKET_URL}/ws"

    # Build URL with properly encoded parameters
    # Option 1: Minimal encoding (just call_sid)
    ws_url_with_params = f"{ws_url}?call_sid={quote(call_sid, safe='')}"

    # Option 2: All parameters (if you need them)
    # ws_url_with_params = (
    #     f"{ws_url}?"
    #     f"call_sid={quote(call_sid, safe='')}&"
    #     f"from_number={quote(from_number, safe='')}&"
    #     f"to_number={quote(to_number, safe='')}"
    # )

    logger.info("=" * 70)
    logger.info("🔗 WebSocket URL Details:")
    logger.info(f"   Full URL: {ws_url_with_params}")
    logger.info("=" * 70)

    # Build TwiML response - use xml.etree for safety
    from xml.etree.ElementTree import Element, SubElement, tostring

    response = Element('Response')
    connect = SubElement(response, 'Connect')
    stream = SubElement(connect, 'Stream')
    stream.set('url', ws_url_with_params)

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <Response>
        <Connect>
            <Stream url="{ws_url}">
                <Parameter name="call_sid" value="{call_sid}" />
                <Parameter name="from_number" value="{from_number}" />
                <Parameter name="to_number" value="{to_number}" />
            </Stream>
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

    # Get language from environment
    language = os.getenv("LANGUAGE", "en-US")

    # Create handler
    handler = TwilioWebSocketHandler(
        websocket=websocket,
        language=language
    )

    # Handle connection
    await handler.conversation_loop()

@app.api_route('/whatsapp', methods=['GET', 'POST'])
async def whatsapp_webhook(request: Request):
    """
    WhatsApp webhook verification endpoint
    Used during webhook setup with WhatsApp Business API
    """
    # Get verification parameters
    if request.method == 'GET':
        params = request.query_params
        hub_mode = params.get('hub.mode')
        hub_challenge = params.get('hub.challenge')
        hub_verify_token = params.get('hub.verify_token')

        # You should configure this token in your environment
        verify_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "your_verify_token")

        if hub_mode == 'subscribe' and hub_verify_token == verify_token:
            print(f"WhatsApp webhook verified at {datetime.now()}")
            return PlainTextResponse(content=hub_challenge, status_code=200)
        else:
            print("WhatsApp webhook verification failed")
            return JSONResponse(
                content={"status": "error", "message": "Verification failed"},
                status_code=403
            )

    payload = await request.json()
    #message = payload['entry'][0]['changes'][0]['value']['messages'][0]['text']['body']
    business_phone = payload['entry'][0]['changes'][0]['value']['metadata']['display_phone_number']
    try:
        customer_phone = payload['entry'][0]['changes'][0]['value']['contacts'][0]['wa_id']
    except KeyError:
        customer_phone = "empty"

    if customer_phone == "empty":
        try:
            customer_phone = payload['entry'][0]['changes'][0]['value']['messages'][0]['from']
        except KeyError:
            customer_phone = "empty"

    if customer_phone != "empty":
        user_input = payload['entry'][0]['changes'][0]['value']['messages'][0]['text']['body']
        logger.info(f"WhatsApp Webhook event received at {datetime.now()}: {payload}")
        result = await get_call_sid(business_phone, customer_phone)
        call_sid = result["call_sid"]
        conversation = ConversationManager(call_sid, business_phone, customer_phone)
        await conversation.initialize()
        ai_response = await conversation.handle_user_input(user_input)
        phone_number_id = "1032272329966741"
        await send_whatsapp_message(phone_number_id, customer_phone, ai_response)
    # IMPORTANT: Always ack fast
    return PlainTextResponse(content="EVENT_RECEIVED", status_code=200)
        # IMPORTANT: Always ack fast

async def get_call_sid(business_phone: str, customer_phone: str) -> dict:
    url = "http://127.0.0.1:5000/api/whatsapp/get_call_sid"
    payload = {
        "business_phone": business_phone,
        "customer_phone": customer_phone
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        return response.json()


async def send_whatsapp_message(phone_number_id: str, to: str, message: str) -> dict:
    url = f"https://graph.facebook.com/v22.0/{phone_number_id}/messages"

    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN','EAAXduQwjoZCwBQyQnxdxhpcf8gZAinqYsnnGpNmQqPeylMsKSlYsoIWXCsCkDxTWqgIiuX0qC5PvJdOp0U81jTVptSsDFUX23DHtyo43iDoKFFge5TsOjOoyM21ObgrLjHdmm4mg3HrGsqJS3oz8RZCmnh1k8xEZA2JvSnVadLXYOgOZAAFrs59xkT4yZAi3T0fCWeLMbB2REFakTY1xIqDS3cI53xkdpqAjWqZBoXwzfSYC0TGZBkNh1TPnClQqURC6gZCMr4yXaq0cbewvzAreZC7J9ZAPqMZD')}",
        "Content-Type": "application/json"
    }

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {
            "body": message
        }
    }

    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))

    logger.info("🚀 Starting Twilio WebSocket Handler")
    logger.info(f"   Port: {port}")
    logger.info(f"   WebSocket endpoint: ws://localhost:{port}/ws")
    logger.info(f"   Voice webhook: http://localhost:{port}/voice")

    uvicorn.run(app, host="0.0.0.0", port=port)