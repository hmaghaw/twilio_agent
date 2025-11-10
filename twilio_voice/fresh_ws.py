"""
Improved WebSocket streaming implementation with better error handling and state management
"""

import os
import logging
import json
import asyncio
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse
from fastapi import HTTPException
from dotenv import load_dotenv
import base64
from pathlib import Path
from twilio.twiml.voice_response import VoiceResponse, Start, Stream
import audioop
import webrtcvad
from typing import Dict, Optional, Any
from pydantic import BaseModel, Field
from pydantic.config import ConfigDict

# Local imports
from eleven_labs_tools import eleven_labs_tools
from twilio_tools import twilio_tools
from conversation_manager.conversation_manager import ConversationManager

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# Constants
TWILIO_URL = os.getenv('TWILIO_URL')
SILENCE_THRESHOLD = 500  # RMS threshold for silence detection
SILENCE_TIMEOUT = 3.0    # Seconds of silence before processing
SAMPLE_RATE = 8000       # Twilio's sample rate
FRAME_DURATION_MS = 30   # Frame duration in ms for VAD

class CallState(BaseModel):
    """Track state for each active call"""
    conversation: Any = Field(default=None, exclude=True)  # Using Any to avoid Pydantic schema issues
    audio_buffer: bytearray = Field(default_factory=bytearray)
    silence_count: int = 0
    is_processing: bool = False
    last_activity: float = 0.0
    call_sid: Optional[str] = None
    business_phone: Optional[str] = None
    customer_phone: Optional[str] = None
    voice_response: Any = None  # Will store VoiceResponse instance

    model_config = ConfigDict(arbitrary_types_allowed=True)

    def __init__(self, **data):
        super().__init__(**data)
        from twilio.twiml.voice_response import VoiceResponse
        self.voice_response = VoiceResponse()

    # Pydantic v2 config


# Store active calls
active_calls: Dict[str, CallState] = {}

@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot with WebSocket Streaming"}

@app.get("/audio/{filename}")
async def get_audio(filename: str):
    # Security check — block path traversal
    if any(x in filename for x in ("..", "/", "\\")):
        raise HTTPException(status_code=400, detail="Invalid filename")

    base_dir = Path(eleven_labs_tools.get_audio_files_path())
    file_path = base_dir / filename

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path=file_path,
        media_type="audio/mpeg",
        filename=filename
    )

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Handle incoming Twilio voice calls"""
    form_data = await request.form()
    call_sid = form_data.get('CallSid')
    business_phone = form_data.get('Called')
    customer_phone = form_data.get('Caller')

    # Initialize call state
    call_state = CallState(
        call_sid=call_sid,
        business_phone=business_phone,
        customer_phone=customer_phone,
        conversation=ConversationManager(call_sid, business_phone, customer_phone)
    )
    active_calls[call_sid] = call_state

    # Play initial greeting
    greeting_url = eleven_labs_tools.elevenlabs_tts_to_wav(
        "Thank you for calling. How can I help you today?"
    )
    call_state.voice_response.play(greeting_url)

    # Start WebSocket stream
    start = Start()
    stream = Stream(url=f"wss://{TWILIO_URL}/stream")
    stream.parameter(name="call_sid", value=call_sid)
    start.append(stream)
    call_state.voice_response.append(start)

    # Keep call open
    call_state.voice_response.pause(length=600)  # 10 minutes max

    return str(call_state.voice_response)

@app.websocket("/stream")
async def stream_audio(websocket: WebSocket):
    """Handle bidirectional WebSocket communication with Twilio"""
    await websocket.accept()
    call_sid = None
    vad = webrtcvad.Vad(2)  # Moderate aggressiveness for VAD

    try:
        # Initial handshake
        msg = await websocket.receive_text()
        data = json.loads(msg)

        event = data.get("event")
        if event == "connected":
            msg = await websocket.receive_text()
            data = json.loads(msg)
            pass

        elif data.get("event") != "start":
            logger.error(f"Expected 'start' event, got: {data}")
            await websocket.close()
            return

        call_sid = data.get("start", {}).get("customParameters", {}).get("call_sid")
        if not call_sid:
            logger.error("No call_sid in start event")
            await websocket.close()
            return

        logger.info(f"WebSocket connected for call: {call_sid}")

        # Initialize call state if not exists
        if call_sid not in active_calls:
            logger.warning(f"Call {call_sid} not found in active calls, creating new state")
            active_calls[call_sid] = CallState(call_sid=call_sid)

        call_state = active_calls[call_sid]

        # Main message processing loop
        while True:
            msg = await websocket.receive_text()
            data = json.loads(msg)
            event = data.get("event")

            if event == "media":
                # Process incoming audio
                payload = base64.b64decode(data["media"]["payload"])
                call_state.audio_buffer.extend(payload)

                # Convert to PCM for VAD
                pcm_chunk = audioop.ulaw2lin(payload, 2)
                rms = audioop.rms(pcm_chunk, 2)

                if rms > SILENCE_THRESHOLD:
                    call_state.silence_count = 0
                    call_state.last_activity = asyncio.get_event_loop().time()
                else:
                    call_state.silence_count += 1

                # Process if we've detected a pause in speech
                if (call_state.silence_count > 50 and
                    not call_state.is_processing and
                    len(call_state.audio_buffer) > 0):

                    call_state.is_processing = True
                    try:
                        # Process the audio in a background task
                        asyncio.create_task(
                            process_audio_buffer(call_sid, call_state)
                        )
                    except Exception as e:
                        logger.error(f"Error processing audio: {e}", exc_info=True)
                        call_state.is_processing = False

            elif event == "stop":
                logger.info(f"Stream stopped for call: {call_sid}")
                break

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for call: {call_sid}")
    except Exception as e:
        logger.error(f"Error in WebSocket handler: {e}", exc_info=True)
    finally:
        if call_sid in active_calls:
            # Clean up call state
            del active_calls[call_sid]
        await websocket.close()





# Update the process_audio_buffer function
async def process_audio_buffer(call_sid: str, call_state: CallState):
    """Process the audio buffer and generate a response"""
    # Add this constant near the top with other constants
    MIN_AUDIO_LENGTH_MS = 500  # Minimum audio length in milliseconds to process
    try:
        # Skip if buffer is too small (less than MIN_AUDIO_LENGTH_MS of audio)
        # 8000 Hz * 2 bytes per sample * (MIN_AUDIO_LENGTH_MS / 1000) seconds
        min_buffer_size = int(8000 * 2 * (MIN_AUDIO_LENGTH_MS / 1000))

        if not call_state.audio_buffer or len(call_state.audio_buffer) < min_buffer_size:
            logger.debug("Skipping processing: Audio buffer too small or empty")
            return

        # Save and transcribe the audio
        audio_data = call_state.audio_buffer.copy()
        call_state.audio_buffer = bytearray()  # Clear buffer

        # Check if audio contains more than just silence
        pcm_data = audioop.ulaw2lin(audio_data, 2)
        rms = audioop.rms(pcm_data, 2)

        if rms < SILENCE_THRESHOLD:
            logger.debug("Skipping processing: Audio is below silence threshold")
            return

        file_name = twilio_tools.save_twilio_audio(audio_data)

        # # Verify the file was created and has content
        # if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
        #     logger.warning(f"Empty audio file was not created: {file_path}")
        #     return

        logger.info(f"Processing audio file: {file_name} (size: {len(audio_data)} bytes, RMS: {rms})")

        transcription = eleven_labs_tools.transcribe_elevenlabs(file_name)

        if transcription and 'text' in transcription and transcription['text'].strip():
            user_text = transcription['text'].strip()
            logger.info(f"Transcribed: {user_text}")

            # Get AI response if we have a conversation manager
            if call_state.conversation:
                ai_response = await call_state.conversation.handle_user_input(user_text)
                logger.info(f"AI Response: {ai_response}")
                # Convert response to speech
                if ai_response:
                    audio_url = eleven_labs_tools.elevenlabs_tts_to_wav(ai_response)
                    twilio_tools.talk(call_sid, audio_url, call_state)
            else:
                logger.warning(f"No conversation manager for call {call_sid}")

    except Exception as e:
        logger.error(f"Error in process_audio_buffer: {e}", exc_info=True)
    finally:
        call_state.is_processing = False

@app.post("/call-events", response_class=PlainTextResponse)
async def call_events(request: Request):
    """Handle Twilio call status events"""
    try:
        form_data = await request.form()
        call_sid = form_data.get("CallSid")
        call_status = form_data.get("CallStatus")

        logger.info(f"Call event - SID: {call_sid}, Status: {call_status}")

        # Clean up call state if call ended
        if call_status in ['completed', 'busy', 'failed', 'no-answer']:
            if call_sid in active_calls:
                del active_calls[call_sid]

        return PlainTextResponse("OK")
    except Exception as e:
        logger.error(f"Error in /call-events: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error"}
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("fresh_ws:app", host="0.0.0.0", port=8000, reload=True)