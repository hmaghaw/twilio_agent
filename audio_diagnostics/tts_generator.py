"""
TTSService - A high-level service for text-to-speech operations
"""

import os
from pathlib import Path
from typing import Optional
from speach_to_text.tts_factory import TTSFactory

"""
Comprehensive Audio Quality Test for Twilio

This script tests every aspect of the audio pipeline to identify quality issues.
Run this BEFORE making a Twilio call to diagnose issues.
"""

import os
import sys
import asyncio
import io
import audioop
import base64
from pydub import AudioSegment
from pydub.playback import play
import tempfile
import wave
from speach_to_text.tts_factory import get_tts_provider


class AudioQualityTester:
    def __init__(self):
        self.issues = []
        self.warnings = []
        self.passed = []

    def examin_tts_quality(self, audio_bytes: bytes):
        """Test 1: Check TTS output quality"""
        print("\n" + "=" * 70)
        print("TEST 1: TTS OUTPUT QUALITY")
        print("=" * 70)

        try:
            audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")

            # Check sample rate
            print(f"Sample Rate: {audio.frame_rate} Hz")
            if audio.frame_rate < 16000:
                self.warnings.append(f"Low TTS sample rate: {audio.frame_rate}Hz (prefer 22050+ for quality)")
            else:
                self.passed.append(f"TTS sample rate OK: {audio.frame_rate}Hz")

            # Check channels
            print(f"Channels: {audio.channels}")
            if audio.channels > 1:
                self.warnings.append("TTS is stereo (will be converted to mono)")
            else:
                self.passed.append("TTS is mono")

            # Check bit depth
            print(f"Bit Depth: {audio.sample_width * 8} bit")
            if audio.sample_width != 2:
                self.warnings.append(f"Non-standard bit depth: {audio.sample_width * 8}bit")
            else:
                self.passed.append("Bit depth OK: 16-bit")

            # Check volume
            print(f"RMS: {audio.rms}")
            print(f"dBFS: {audio.dBFS:.2f}")
            print(f"Max: {audio.max}")

            if audio.dBFS < -20:
                self.warnings.append(f"TTS audio very quiet: {audio.dBFS:.2f}dBFS")
            elif audio.dBFS > -3:
                self.warnings.append(f"TTS audio might clip: {audio.dBFS:.2f}dBFS")
            else:
                self.passed.append(f"TTS volume OK: {audio.dBFS:.2f}dBFS")

            # Check for silence
            if audio.rms < 100:
                self.issues.append(f"TTS audio is too quiet (RMS: {audio.rms})")

            # Check duration
            duration = len(audio) / 1000.0
            print(f"Duration: {duration:.2f}s")
            if duration < 0.5:
                self.warnings.append(f"Very short audio: {duration:.2f}s")

            return audio

        except Exception as e:
            self.issues.append(f"Failed to load TTS audio: {e}")
            raise

    def examin_conversion_accuracy(self, original_audio: AudioSegment):
        """Test 2: Check conversion maintains correct timing"""
        print("\n" + "=" * 70)
        print("TEST 2: CONVERSION ACCURACY")
        print("=" * 70)

        # Original duration
        original_duration = len(original_audio) / 1000.0
        print(f"Original duration: {original_duration:.3f}s")

        # Convert to 8kHz
        converted = original_audio.set_channels(1)
        if converted.sample_width != 2:
            converted = converted.set_sample_width(2)

        print(f"Before resample: {converted.frame_rate}Hz")
        converted = converted.set_frame_rate(8000)
        print(f"After resample: {converted.frame_rate}Hz")

        # Check duration after conversion
        converted_duration = len(converted) / 1000.0
        print(f"Converted duration: {converted_duration:.3f}s")

        # Calculate ratio
        ratio = converted_duration / original_duration
        print(f"Duration ratio: {ratio:.4f}x")

        if abs(ratio - 1.0) < 0.001:
            self.passed.append(f"Conversion preserves duration perfectly (ratio: {ratio:.4f})")
        elif abs(ratio - 1.0) < 0.01:
            self.passed.append(f"Conversion duration OK (ratio: {ratio:.4f})")
        else:
            self.issues.append(f"Duration changed! Ratio: {ratio:.4f} (should be 1.0)")
            if ratio > 1.0:
                self.issues.append(f"  → Audio will play {ratio:.2f}x SLOWER (underwater effect)")
            else:
                self.issues.append(f"  → Audio will play {1 / ratio:.2f}x FASTER (chipmunk effect)")

        return converted

    def examin_mulaw_conversion(self, audio_8khz: AudioSegment):
        """Test 3: Check mulaw conversion"""
        print("\n" + "=" * 70)
        print("TEST 3: MULAW CONVERSION")
        print("=" * 70)

        # Get PCM
        pcm_data = audio_8khz.raw_data
        print(f"PCM size: {len(pcm_data)} bytes")

        # Expected PCM size
        duration = len(audio_8khz) / 1000.0
        expected_pcm = int(8000 * 2 * duration)  # 8kHz * 2 bytes * duration
        print(f"Expected PCM: {expected_pcm} bytes")

        if abs(len(pcm_data) - expected_pcm) > expected_pcm * 0.01:
            self.issues.append(f"PCM size mismatch: got {len(pcm_data)}, expected {expected_pcm}")
        else:
            self.passed.append("PCM size correct")

        # Convert to mulaw
        mulaw_data = audioop.lin2ulaw(pcm_data, 2)
        print(f"Mulaw size: {len(mulaw_data)} bytes")

        # Expected mulaw size (1 byte per sample)
        expected_mulaw = expected_pcm // 2
        print(f"Expected mulaw: {expected_mulaw} bytes")

        if abs(len(mulaw_data) - expected_mulaw) > expected_mulaw * 0.01:
            self.issues.append(f"Mulaw size mismatch: got {len(mulaw_data)}, expected {expected_mulaw}")
        else:
            self.passed.append("Mulaw size correct")

        # Calculate duration
        mulaw_duration = len(mulaw_data) / 8000.0
        print(f"Mulaw duration: {mulaw_duration:.3f}s")

        original_duration = len(audio_8khz) / 1000.0
        ratio = mulaw_duration / original_duration
        print(f"Duration ratio: {ratio:.4f}x")

        if abs(ratio - 1.0) > 0.01:
            self.issues.append(f"Mulaw duration wrong: {ratio:.4f}x")
        else:
            self.passed.append(f"Mulaw duration correct: {ratio:.4f}x")

        return mulaw_data

    def examin_mulaw_quality(self, mulaw_data: bytes):
        """Test 4: Check mulaw data quality"""
        print("\n" + "=" * 70)
        print("TEST 4: MULAW DATA QUALITY")
        print("=" * 70)

        # Check for all-zero or all-FF (silence/error indicators)
        unique_bytes = set(mulaw_data[:1000])  # Check first 1000 bytes
        print(f"Unique byte values in first 1000: {len(unique_bytes)}")

        if len(unique_bytes) < 10:
            self.issues.append(f"Very few unique mulaw values: {len(unique_bytes)} (might be silence or error)")
        elif len(unique_bytes) < 50:
            self.warnings.append(f"Limited mulaw variation: {len(unique_bytes)} unique values")
        else:
            self.passed.append(f"Good mulaw variation: {len(unique_bytes)} unique values")

        # Check for common values
        if 0xFF in list(mulaw_data[:100]):
            count_ff = list(mulaw_data[:100]).count(0xFF)
            if count_ff > 50:
                self.warnings.append(f"Many 0xFF bytes (silence?): {count_ff}/100")

        # Convert back to PCM to check quality
        pcm_reconstructed = audioop.ulaw2lin(mulaw_data, 2)
        audio_reconstructed = AudioSegment(
            data=pcm_reconstructed,
            sample_width=2,
            frame_rate=8000,
            channels=1
        )

        print(f"Reconstructed RMS: {audio_reconstructed.rms}")
        print(f"Reconstructed dBFS: {audio_reconstructed.dBFS:.2f}")

        if audio_reconstructed.rms < 100:
            self.issues.append(f"Reconstructed audio too quiet: RMS {audio_reconstructed.rms}")
        else:
            self.passed.append(f"Reconstructed audio volume OK: RMS {audio_reconstructed.rms}")

        return audio_reconstructed

    def examin_chunk_sending(self, mulaw_data: bytes):
        """Test 5: Check chunking for Twilio"""
        print("\n" + "=" * 70)
        print("TEST 5: TWILIO CHUNK SENDING")
        print("=" * 70)

        chunk_size = 160  # 20ms at 8kHz
        total_chunks = len(mulaw_data) // chunk_size
        last_chunk_size = len(mulaw_data) % chunk_size

        print(f"Total mulaw bytes: {len(mulaw_data)}")
        print(f"Chunk size: {chunk_size} bytes (20ms)")
        print(f"Full chunks: {total_chunks}")
        print(f"Last chunk: {last_chunk_size} bytes")

        if last_chunk_size > 0:
            self.warnings.append(f"Last chunk is partial: {last_chunk_size} bytes (will be padded)")

        # Calculate timing
        total_duration = len(mulaw_data) / 8000.0
        chunks_duration = (total_chunks * chunk_size) / 8000.0

        print(f"Audio duration: {total_duration:.3f}s")
        print(f"Chunks duration: {chunks_duration:.3f}s")

        # Calculate send time with 20ms delays
        send_time = total_chunks * 0.02
        print(f"Time to send (at 20ms/chunk): {send_time:.3f}s")

        ratio = send_time / total_duration
        print(f"Real-time ratio: {ratio:.4f}x")

        if abs(ratio - 1.0) < 0.05:
            self.passed.append(f"Sending timing correct: {ratio:.4f}x real-time")
        else:
            self.warnings.append(f"Sending timing off: {ratio:.4f}x real-time")

    def save_example_files(self, original: AudioSegment, converted: AudioSegment,
                      reconstructed: AudioSegment):
        """Save test files for manual listening"""
        print("\n" + "=" * 70)
        print("SAVING TEST FILES")
        print("=" * 70)

        files = []

        # Save original
        original.export("recording/try1_original.wav", format="wav")
        files.append("recording/try1_original.wav")
        print("✓ Saved: recording/try1_original.wav (TTS output)")

        # Save converted (8kHz)
        converted.export("recording/try2_converted_8khz.wav", format="wav")
        files.append("recording/try2_converted_8khz.wav")
        print("✓ Saved: recording/try2_converted_8khz.wav (After conversion to 8kHz)")

        # Save reconstructed (after mulaw roundtrip)
        reconstructed.export("recording/try3_reconstructed.wav", format="wav")
        files.append("recording/try3_reconstructed.wav")
        print("✓ Saved: recording/try3_reconstructed.wav (After mulaw conversion)")

        print("\n" + "=" * 70)
        print("LISTENING TEST")
        print("=" * 70)
        print("Listen to these files in order:")
        print("1. try1_original.wav     - Should sound good")
        print("2. try2_converted_8khz.wav - Should sound same speed (phone quality)")
        print("3. try3_reconstructed.wav  - Should match #2 (this goes to Twilio)")
        print()
        print("If #3 sounds bad, the issue is in the conversion.")
        print("If #3 sounds good, the issue is in how it's sent to Twilio.")

        return files

    def print_summary(self):
        """Print test summary"""
        print("\n" + "=" * 70)
        print("TEST SUMMARY")
        print("=" * 70)

        print(f"\n✅ PASSED ({len(self.passed)}):")
        for item in self.passed:
            print(f"  • {item}")

        if self.warnings:
            print(f"\n⚠️  WARNINGS ({len(self.warnings)}):")
            for item in self.warnings:
                print(f"  • {item}")

        if self.issues:
            print(f"\n❌ ISSUES ({len(self.issues)}):")
            for item in self.issues:
                print(f"  • {item}")
            print("\n🔧 THESE ISSUES WILL CAUSE QUALITY PROBLEMS!")
        else:
            print("\n✅ NO CRITICAL ISSUES FOUND!")
            print("If quality is still bad, the issue might be:")
            print("  • TTS provider voice quality")
            print("  • Network issues during call")
            print("  • Twilio account settings")
            print("  • Phone/carrier quality")


async def trywith_tts(tts_provider, text: str, language: str = 'en-US'):
    """Test with actual TTS"""
    print("\n" + "=" * 70)
    print(f"TESTING WITH TTS: {tts_provider.provider_name}")
    print("=" * 70)
    print(f"Text: {text}")
    print(f"Language: {language}")

    # Generate TTS
    print("\nGenerating TTS audio...")
    audio_bytes = await tts_provider.synthesize(text=text, language=language)
    print(f"✓ Generated {len(audio_bytes)} bytes")

    # Run tests
    tester = AudioQualityTester()

    original = tester.examin_tts_quality(audio_bytes)
    converted = tester.examin_conversion_accuracy(original)
    mulaw_data = tester.examin_mulaw_conversion(converted)
    reconstructed = tester.examin_mulaw_quality(mulaw_data)
    tester.examin_chunk_sending(mulaw_data)
    tester.save_example_files(original, converted, reconstructed)
    tester.print_summary()

    return tester


async def trywith_file(audio_file: str):
    """Test with audio file"""
    print("\n" + "=" * 70)
    print(f"TESTING WITH FILE: {audio_file}")
    print("=" * 70)

    with open(audio_file, 'rb') as f:
        audio_bytes = f.read()

    print(f"Loaded {len(audio_bytes)} bytes")

    # Run tests
    tester = AudioQualityTester()

    original = tester.examin_tts_quality(audio_bytes)
    converted = tester.examin_conversion_accuracy(original)
    mulaw_data = tester.examin_mulaw_conversion(converted)
    reconstructed = tester.examin_mulaw_quality(mulaw_data)
    tester.examin_chunk_sending(mulaw_data)
    tester.save_example_files(original, converted, reconstructed)
    tester.print_summary()

    return tester


class TTSService:
    """
    A service class for text-to-speech operations with simplified interface.
    Handles file management and audio playback.
    """

    def __init__(
            self,
            output_dir: str = "tts_output",
            engine: Optional[str] = None
    ):
        """
        Initialize the TTSService.

        Args:
            output_dir: Directory to save audio files (default: 'tts_output')
            engine: TTS engine to use (default: from TTS_ENGINE env var or 'elevenlabs')
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.tts = TTSFactory.create(engine)

    def create_file_path(self, audio_bytes,engine, output_format, file_type):
        from datetime import datetime
        import hashlib

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        text_hash = hashlib.md5(audio_bytes).hexdigest()[:8]
        filename = f"tts_{engine}_{output_format}_{timestamp}_{text_hash}.{file_type.lstrip('.')}"
        output_path = str(self.output_dir / filename)
        return output_path

    def save_audio_to_file(
            self,
            audio_bytes: bytes,
            engine,
            output_format,
            file_type: str = "mp3"
    ) -> str:
        """
        Save audio bytes to a file with the specified format.

        Args:
            audio_bytes: Raw audio data
            file_type: Output file type (e.g., 'mp3', 'wav', 'pcm')

        Returns:
            Path to the saved audio file
        """
        output_path = self.create_file_path(audio_bytes,engine, output_format, file_type)

        try:
            with open(output_path, 'wb') as f:
                f.write(audio_bytes)
            return output_path
        except Exception as e:
            raise IOError(f"Failed to save audio to {output_path}: {str(e)}")

    def convert_audio_format(self, audio_bytes: bytes, file_type: str = "mp3"):
        if file_type.lower() != 'mp3':
            from pydub import AudioSegment
            from io import BytesIO

            # Load the audio (assuming it's in mp3 format from the TTS)
            audio = AudioSegment.from_mp3(BytesIO(audio_bytes))

            # Convert to the desired format
            output = BytesIO()
            if file_type.lower() == 'wav':
                audio.export(output, format='wav')
            elif file_type.lower() == 'pcm':
                # For raw PCM, we need to specify the format
                audio = audio.set_frame_rate(8000).set_channels(1).set_sample_width(2)
                output = audio.raw_data
            elif file_type.lower() == 'raw':
                # Raw audio data
                output = audio.raw_data
            else:
                # For other formats, try to export directly
                audio.export(output, format=file_type.lower())

            if isinstance(output, BytesIO):
                output.seek(0)
                audio_bytes = output.read()

        return audio_bytes

    async def play_voice(
            self,
            text: str,
            voice: Optional[str] = None,
            language: str = 'en-US'
    ) -> None:
        """
        Convert text to speech and play it immediately.

        Args:
            text: Text to convert to speech
            voice: Voice ID/name to use (provider-specific)
            language: Language code (e.g., 'en-US', 'ar-SA')
        """
        # Generate speech in memory
        audio_data = await self.tts.synthesize(
            text=text,
            voice=voice,
            language=language
        )

        # Play the audio
        try:
            import sounddevice as sd
            import soundfile as sf
            import io

            # Create a file-like object from bytes
            audio_file = io.BytesIO(audio_data)

            # Read and play the audio
            data, samplerate = sf.read(audio_file)
            sd.play(data, samplerate)
            sd.wait()  # Wait until playback is finished

        except ImportError:
            raise ImportError(
                "Audio playback requires sounddevice and soundfile. "
                "Install with: pip install sounddevice soundfile"
            )

    def convert_to_wav(self, audio_bytes, engine, output_format, frame_rate=8000):
        audio = AudioSegment(
            data=audio_bytes,
            sample_width=2,  # 16-bit = 2 bytes per sample
            frame_rate=frame_rate,  # 8 kHz = 8000 samples/sec
            channels=1  # mono
        )
        output_path = self.create_file_path(audio_bytes, engine, output_format, "wav")

        audio.export(output_path, format="wav")
        return output_path

    def mp3_to_twilio_pcm(self, mp3_bytes, output_path="audio_diagnostics/recording/converted.wav"):
        # Decode
        audio = AudioSegment.from_file(io.BytesIO(mp3_bytes), format="mp3")

        # Convert to mono first (preserves more information)
        audio = audio.set_channels(1)

        # Normalize BEFORE resampling for better dynamics
        # -14 dBFS gives more headroom, -16 is safer for preventing clipping
        target_dBFS = -14.0  # Try -14 to -16 range
        change = target_dBFS - audio.dBFS
        audio = audio.apply_gain(change)

        # Apply high-pass filter to remove rumble/noise below speech range
        # Then resample with enhanced quality
        audio.export(output_path, format="wav", parameters=[
    "-af", "highpass=f=100,equalizer=f=3000:t=q:w=1:g=4",
    "-ar", "8000",
    "-ac", "1",
    "-acodec", "pcm_s16le"
])

        # Re-import to get raw_data at correct sample rate
        processed = AudioSegment.from_wav(output_path)
        return processed.raw_data

# Example usage
if __name__ == "__main__":
    import asyncio


    async def example():
        engines = ["elevenlabs", "amazon_polly", "openai_tts", "gtts"]
        engine=engines[2]
        output_format = ""
        text = "Thank you for calling masrawy. How can I help you today?"
        tts_service = TTSService(output_dir="recording", engine=engine)
        output_format = "mp3_22050_32"
        #output_format = "mp3_44100_192"
        #output_format = "pcm_8000"
        #output_format = "pcm_16000"
        # First get the audio bytes from the TTS provider
        audio_bytes = await tts_service.tts.synthesize(text=text)
        if 'pcm' in output_format:
            tts_service.convert_to_wav(audio_bytes, engine, output_format, frame_rate=24000)
        else:
            file_path = tts_service.save_audio_to_file(audio_bytes, engine, output_format, file_type="mp3")
            wav_file_path = tts_service.create_file_path(audio_bytes, engine, output_format, file_type="wav")
            tts_service.mp3_to_twilio_pcm(audio_bytes, wav_file_path)

        print(f"Audio file created at: {file_path}")

        # Update_audio_bytes = tts_service.convert_audio_format(audio_bytes, file_type="mp3")
        # file_path = tts_service.save_audio_to_file(Update_audio_bytes, file_type="mp3")
        # # Create and save an audio file
        #
        # print(f"Audio file created at: {file_path}")
        #
        # # Play audio directly
        # await tts_service.play_voice("This is a test of audio playback.")
        #
        await trywith_file(file_path)

    asyncio.run(example())