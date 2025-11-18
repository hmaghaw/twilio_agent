import os
import asyncio
import json
import sounddevice as sd
import numpy as np
import requests
import websockets
from elevenlabs import ElevenLabs
from elevenlabs.play import play
from dotenv import load_dotenv
from conversation_manager.conversation_manager import ConversationManager

# ---------- CONFIG ----------
load_dotenv()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
SAMPLE_RATE = 16000
MODEL_STT = "scribe_v1"
MODEL_TTS = "eleven_multilingual_v2"
VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"

# ---------- INIT ----------
elevenlabs = ElevenLabs(api_key=ELEVENLABS_API_KEY)

# ---------- JWT TOKEN ----------
def get_realtime_token():
    """Request temporary JWT for ElevenLabs realtime API."""
    url = "https://api.elevenlabs.io/v1/realtime/token"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}
    r = requests.post(url, headers=headers)
    if r.status_code == 200:
        token = r.json().get("token")
        print("✅ Realtime JWT acquired.")
        return token
    else:
        raise RuntimeError(f"❌ Failed to get JWT token: {r.text}")

# ---------- AUDIO STREAM ----------
async def stream_mic_to_ws(ws):
    """Capture microphone audio and stream to ElevenLabs in real time."""
    loop = asyncio.get_event_loop()

    def callback(indata, frames, time, status):
        if status:
            print(status)
        audio_bytes = (indata * 32767).astype(np.int16).tobytes()
        asyncio.run_coroutine_threadsafe(ws.send(audio_bytes), loop)

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, callback=callback, dtype="float32"):
        await asyncio.sleep(5)  # speak for ~5s (adjust as needed)
        await ws.send("end")

# ---------- REALTIME STT ----------
async def realtime_transcribe():
    """Connect to ElevenLabs realtime STT and return transcript."""
    token = get_realtime_token()
    url = f"wss://api.elevenlabs.io/v1/realtime/speech-to-text?model_id={MODEL_STT}"
    headers = [("Authorization", f"Bearer {token}")]

    async with websockets.connect(url, extra_headers=headers, ping_interval=None) as ws:
        print("🎙 Connected to ElevenLabs realtime STT WebSocket")
        await ws.send(json.dumps({"event": "start"}))
        await stream_mic_to_ws(ws)
        print("🛑 Recording stopped, waiting for transcript...")

        async for message in ws:
            data = json.loads(message)
            if "text" in data:
                transcript = data["text"].strip()
                if transcript:
                    print(f"🗣️ You said: {transcript}")
                    return transcript

# ---------- ELEVENLABS TTS ----------
def talk(text):
    """Convert AI text response to speech and play."""
    if not text or not text.strip():
        return
    print(f"🤖 AI: {text}")
    audio = elevenlabs.text_to_speech.convert(
        text=text,
        voice_id=VOICE_ID,
        model_id=MODEL_TTS,
        output_format="mp3_44100_128",
    )
    play(audio)

# ---------- MAIN LOOP ----------
async def run():
    call_sid = "hany_realtime_demo"
    business_phone = "+13657995270"
    customer_phone = "+16476248506"
    conversation = ConversationManager(call_sid, business_phone, customer_phone)

    # Initial AI greeting
    first_response = await conversation.get_ai_response()
    talk(first_response["content"])

    while True:
        try:
            text = await realtime_transcribe()
        except Exception as e:
            print(f"❌ Realtime STT error: {e}")
            continue

        if not text or text.lower() in ["exit", "quit", "stop"]:
            print("👋 Ending conversation.")
            break

        ai_response = await conversation.handle_user_input(text)
        if ai_response == "Hangup":
            print("☎️ Conversation ended.")
            break

        talk(ai_response)

if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n🛑 Conversation manually stopped.")
