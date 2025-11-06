import os
import asyncio
import random
import string
from datetime import datetime, timezone
from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs
from elevenlabs.play import play
from conversation_manager.conversation_manager import ConversationManager
import sounddevice as sd
from scipy.io.wavfile import write
import requests
import numpy as np
# ---------- SETUP ----------
load_dotenv()
ELEVENLABS_API_KEY=os.getenv("ELEVENLABS_API_KEY")
elevenlabs = ElevenLabs(
    api_key=os.getenv("ELEVENLABS_API_KEY"),
)

def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))

# ---------- AUDIO UTILITIES ----------
def record_until_silence(filename="input.wav", samplerate=44100, silence_threshold=500, silence_duration=1.0):
    print("🎤 Speak (auto-stop when silent)...")
    chunk_duration = 0.1  # seconds
    chunk_samples = int(samplerate * chunk_duration)
    silence_chunks = int(silence_duration / chunk_duration)
    buffer = []
    silence_count = 0

    with sd.InputStream(samplerate=samplerate, channels=1, dtype='int16') as stream:
        while True:
            chunk, _ = stream.read(chunk_samples)
            buffer.append(chunk)
            amplitude = np.abs(chunk).mean()

            if amplitude < silence_threshold:
                silence_count += 1
            else:
                silence_count = 0

            if silence_count > silence_chunks:
                break

    audio = np.concatenate(buffer, axis=0)
    write(filename, samplerate, audio)
    print("✅ Recording finished (silence detected).")

def transcribe_audio(filename="input.wav"):
    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}
    files = {"file": open(filename, "rb")}
    data = {"model_id": "scribe_v1"}  # ✅ specify model

    response = requests.post(url, headers=headers, files=files, data=data)
    if response.status_code == 200:
        text = response.json().get("text", "")
        print(f"🗣️ You said: {text}")
        return text
    else:
        print("❌ Transcription failed:", response.text)
        return None

def talk(text):
    if not text.strip():
        return
    print(f"🤖 AI: {text}")
    audio = elevenlabs.text_to_speech.convert(
        text=text,
        voice_id="JBFqnCBsd6RMkjVDRZzb",
        model_id="eleven_multilingual_v2",
        output_format="mp3_44100_128",
    )
    play(audio)

# ---------- MAIN LOOP ----------
async def run():
    random_string = generate_random_string(min_length=10, max_length=10)
    call_sid = f"hany_{random_string}"
    business_phone = "+13657995270"  # Nora Cakes
    customer_phone = "+16476248506"

    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    first_response = await conversation.get_ai_response()
    talk(first_response["content"])

    while True:
        record_until_silence()
        user_input = transcribe_audio()

        if not user_input or user_input.lower() in ["exit", "quit", "stop"]:
            print("Ending conversation...")
            now = datetime.now(timezone.utc)
            conversation.sync_redis_with_db(now.strftime('%a, %d %b %Y %H:%M:%S %z'))
            break

        ai_response = await conversation.handle_user_input(user_input)
        if ai_response == 'Hangup':
            print("☎️ Conversation ended.")
            now = datetime.now(timezone.utc)
            conversation.sync_redis_with_db(now.strftime('%a, %d %b %Y %H:%M:%S %z'))
            break

        talk(ai_response)

if __name__ == "__main__":
    asyncio.run(run())
