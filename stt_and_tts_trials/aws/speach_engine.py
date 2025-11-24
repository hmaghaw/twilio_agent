import boto3
import asyncio
import sounddevice as sd
import soundfile as sf
# from amazon_transcribe.client import TranscribeStreamingClient
# from amazon_transcribe.handlers import TranscriptResultStreamHandler
# from amazon_transcribe.model import TranscriptEvent


class SpeechEngine:
    def __init__(self, region_name="us-east-1"):
        """Initialize AWS clients."""
        self.region_name = region_name
        self.polly = boto3.client("polly", region_name=region_name)

    # ---------------------------------------------------
    # 🔊 Text → Speech (Amazon Polly)
    # ---------------------------------------------------
    def text_to_speech(
            self,
            text,
            output_file="output.mp3",
            voice_id="Joanna",
            language_code="en-US",
            engine="neural",  # default to neural
            text_type="text"
    ):
        """
        Converts text to speech using Amazon Polly, supporting Neural voices.
        """
        print(f"🎧 Generating speech with {voice_id} ({engine}, {language_code})...")

        response = self.polly.synthesize_speech(
            Text=text,
            TextType=text_type,
            OutputFormat="mp3",
            VoiceId=voice_id,
            LanguageCode=language_code,
            Engine=engine
        )

        with open(output_file, "wb") as f:
            f.write(response["AudioStream"].read())

        print(f"✅ Saved to {output_file}")
        return output_file

    def list_voices(self, engine="neural", language_code=None):
        """List available Polly voices by engine and language."""
        params = {"Engine": engine}
        if language_code:
            params["LanguageCode"] = language_code
        response = self.polly.describe_voices(**params)
        return [
            {
                "VoiceId": v["Id"],
                "Language": v["LanguageCode"],
                "Gender": v["Gender"]
            }
            for v in response["Voices"]
        ]

    # ---------------------------------------------------
    # 🎙️ Speech → Text (Amazon Transcribe Streaming)
    # ---------------------------------------------------
    async def _transcribe_stream(self, audio_stream):
        """
        Internal coroutine that sends audio chunks and prints transcription results in real-time.
        """
        client = TranscribeStreamingClient(region=self.region_name)
        stream = await client.start_stream_transcription(
            language_code="en-US",
            media_sample_rate_hz=16000,
            media_encoding="pcm",
        )

        async def write_chunks():
            async for chunk in audio_stream():
                await stream.input_stream.send_audio_event(audio_chunk=chunk)
            await stream.input_stream.end_stream()

        class MyEventHandler(TranscriptResultStreamHandler):
            async def handle_transcript_event(self, event: TranscriptEvent):
                results = event.transcript.results
                for result in results:
                    if result.is_partial:
                        continue
                    for alt in result.alternatives:
                        print("📝 Transcript:", alt.transcript)

        handler = MyEventHandler(stream.output_stream)
        await asyncio.gather(write_chunks(), handler.handle_events())

    async def speech_to_text(self, audio_file_path):
        """
        Transcribes a local WAV/PCM file in real time using Amazon Transcribe Streaming.
        """

        def audio_stream():
            """Generator that yields PCM audio chunks from file."""
            def generator():
                with sf.SoundFile(audio_file_path, "r") as f:
                    for block in f.blocks(blocksize=1024, dtype="int16"):
                        yield block.tobytes()
            return generator

        print(f"🎙️ Streaming transcription from file: {audio_file_path}")
        await self._transcribe_stream(audio_stream)

    # ---------------------------------------------------
    # 🎤 Record from Microphone and Transcribe
    # ---------------------------------------------------
    async def speech_to_text_from_mic(self, duration=5):
        """Captures live microphone input and transcribes it in real time."""
        fs = 16000
        print(f"🎤 Recording for {duration} seconds...")
        recording = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype="int16")
        sd.wait()

        async def audio_stream():
            yield recording.tobytes()

        print("🚀 Starting real-time transcription...")
        await self._transcribe_stream(audio_stream)
