import os
import logging
import json
from fastapi import FastAPI, Request, Response, Form
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi import WebSocket, WebSocketDisconnect
from dotenv import load_dotenv
from conversation_manager.conversation_manager import ConversationManager
import base64
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
import time
import audioop
import webrtcvad

from eleven_labs_tools import elevenlabs_tools
from twilio_tools import twilio_tools

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

TWILIO_URL = os.getenv('TWILIO_URL')


pass
@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot with ElevenLabs TTS is running"}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    # 🔒 Security check — block path traversal
    if any(x in filename for x in ("..", "/", "\\")):
        raise HTTPException(status_code=400, detail="Invalid filename")

    # 🧩 Get audio base path
    base_dir = Path(elevenlabs_tools.get_audio_files_path())

    # 🧩 Build full file path
    file_path = base_dir / filename

    # 🪵 Debug logs
    print(f"Looking for file at: {file_path}")
    print(f"File exists: {file_path.exists()}")

    # 🚨 File existence check
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    # ✅ Return audio file
    return FileResponse(
        path=file_path,
        media_type="audio/mpeg",
        filename=filename
    )

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Twilio hits this first when a call starts."""
    form_data = await request.form()
    call_sid = form_data.get('CallSid')
    business_phone = form_data.get('Called')
    customer_phone = form_data.get('Caller')

    voice_response = VoiceResponse()

    # 🧩 1. Play greeting FIRST
    greeting_url = elevenlabs_tools.elevenlabs_tts_to_wav("Thank You for Calling Masrawy. How can I help you?")
    voice_response.play(greeting_url)

    # 🧩 2. Then start the WebSocket stream
    start = Start()
    stream = Stream(url=f"wss://{TWILIO_URL}/stream")
    stream.parameter(name="business_phone", value=business_phone)
    stream.parameter(name="customer_phone", value=customer_phone)
    stream.parameter(name="call_sid", value=call_sid)
    start.append(stream)
    voice_response.append(start)

    # 🧩 3. Keep the call active (optional long pause)

    print(f"📞 Call started: {call_sid}")
    # Keep call open for up to 10 min
    voice_response.pause(length=600)


    return str(voice_response)

# ---------- MAIN TWILIO STREAM ----------
@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    """Receive Twilio audio and save to a .wav file with better quality."""
    await websocket.accept()
    print("🎧 Twilio stream connected")
    silence_count = 0
    frames = bytearray()
    vad = webrtcvad.Vad(2)  # sensitivity: 0–3 (higher = more aggressive)
    try:
        while True:
            msg = await websocket.receive_text()
            data = json.loads(msg)
            event = data["event"]
            if event == "start":
                start_data = data["start"]
                params = start_data.get("customParameters", {})
                business_phone = params.get("business_phone")
                customer_phone = params.get("customer_phone")
                call_sid = params.get("call_sid")
                print(f"📞 Call started: {call_sid}")
                conversation = ConversationManager(call_sid, business_phone, customer_phone)

            if event == "media":
                payload = base64.b64decode(data["media"]["payload"])
                frames.extend(payload)
                pcm_chunk = audioop.ulaw2lin(payload, 2)
                rms = audioop.rms(pcm_chunk, 2)

                if rms > 500:
                    silence_count = 0
                    # keep μ-law for saving
                    print(f"🎤 Speech detected (RMS={rms})")
                else:
                    silence_count += 1
                    print(f"🤫 {silence_count} Silence (RMS={rms})")

                if silence_count > 50:
                    silence_count = 0
                    print("=============== 🤫 Silence gap reached ===============")
                    text = transcribe_user_input(frames)
                    if len(text.strip()) > 0:
                        print(f"User: {text}")
                        frames.clear()
                        ai_response = await conversation.handle_user_input(text)
                        print(f"AI: {ai_response}")
                        talk(call_sid, ai_response)
                        

            elif event == "stop":
                print("🛑 Stream stopped — saving audio...")
                twilio_tools.save_twilio_audio(frames)

    except WebSocketDisconnect:
        print("❌ Twilio disconnected before stop event")

# ✅ NEW ENDPOINT — handles call end/hangup
@app.post("/call-events", response_class=PlainTextResponse)
async def call_events(request: Request):
    """Handle Twilio call status events like 'completed' (hangup)"""
    try:
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        call_status = form_data.get("CallStatus")  # 'completed', 'busy', 'no-answer', etc.
        duration = form_data.get("CallDuration", "0")
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        direction = form_data.get('Direction')
        timestamp = form_data.get('Timestamp')

        logger.info(f"📞 Call ended - SID: {call_sid}, Status: {call_status}, Duration: {duration} sec")

        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                           customer_phone=customer_phone)
        conversation.sync_redis_with_db(timestamp, call_status, duration, direction)

        return PlainTextResponse("OK")
    except Exception as e:
        logger.error(f"❌ Error in /call-events: {str(e)}", exc_info=True)
        return PlainTextResponse("Error", status_code=500)


@app.get("/twiml/play/{audio_url:path}")
async def twiml_play(audio_url: str):
    """Endpoint that returns TwiML XML to play audio"""
    response = VoiceResponse()
    response.play(audio_url)

    # Optionally resume streaming after playback:
    start = Start()
    stream = Stream(url=f"wss://{TWILIO_URL}/stream")
    start.append(stream)
    response.append(start)

    return str(response)


def transcribe_user_input(frames):
    file_path = twilio_tools.save_twilio_audio(frames)
    user_input = elevenlabs_tools.transcribe_elevenlabs(file_path)
    return user_input['text']

def talk(call_sid, text):
    audio_url = elevenlabs_tools.elevenlabs_tts_to_wav(text)
    twilio_tools.talk(call_sid, audio_url)

# ---------- RUN ----------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main_one_direction:app", host="0.0.0.0", port=8000)
