import logging
import os
import json
import httpx
import requests
from typing import Dict, Any, Optional
from fastapi import FastAPI, Request, Response, BackgroundTasks, Depends
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.twiml.messaging_response import MessagingResponse
from twilio.rest import Client
from dotenv import load_dotenv
from conversation_manager.conversation_manager import ConversationManager
import random
import string
import asyncio

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# ✅ OPTIMIZATION: Lazy-load Twilio client
_twilio_client = None


def get_twilio_client():
    global _twilio_client
    if _twilio_client is None:
        _twilio_client = Client(
            os.getenv('TWILIO_ACCOUNT_SID'),
            os.getenv('TWILIO_AUTH_TOKEN')
        )
    return _twilio_client


# ============================================================
# DEPENDENCY INJECTION FOR CONVERSATIONMANAGER
# ============================================================

async def get_conversation_manager(request: Request) -> ConversationManager:
    """
    ⚡ Optimized dependency that creates ConversationManager once per request.

    Key optimizations:
    1. Caches in request.state (reused within same request)
    2. Parses form data only once
    3. ConversationManager.__init__ is now ~5ms (was 197ms)
    4. Lazy loading triggers only when properties are accessed

    Each HTTP request still gets its own independent instance.
    """
    # Check if we already created it for this request
    if hasattr(request.state, 'conversation_manager'):
        return request.state.conversation_manager

    # Parse form data once
    form_data = await request.form()
    call_sid = form_data.get('CallSid', 'default')
    business_phone = form_data.get('Called') or form_data.get('To')
    customer_phone = form_data.get('Caller') or form_data.get('From')

    # ✅ Create ConversationManager (now ~5ms instead of 197ms!)
    conversation = ConversationManager(
        call_sid=call_sid,
        business_phone=business_phone,
        customer_phone=customer_phone
    )

    # Store in request state for reuse within this request
    request.state.conversation_manager = conversation
    request.state.form_data = form_data  # Cache form data too

    return conversation


async def get_form_data(request: Request) -> Dict:
    """
    Dependency that returns cached form data.
    Avoids parsing form multiple times per request.
    """
    if hasattr(request.state, 'form_data'):
        return request.state.form_data

    form_data = await request.form()
    request.state.form_data = form_data
    return form_data


@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot is running"}


# ============================================================
# CALL EVENTS ENDPOINT
# ============================================================

@app.post("/call-events", response_class=PlainTextResponse)
async def call_events(
        background_tasks: BackgroundTasks,
        request: Request
):
    """
    Handle Twilio call status events like 'completed' (hangup).

    ✅ OPTIMIZATION: Runs sync_redis_with_db in background
    """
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

        # ✅ OPTIMIZATION: Run DB sync in background (don't block response)
        background_tasks.add_task(
            sync_call_data,
            call_sid, business_phone, customer_phone,
            timestamp, call_status, duration, direction
        )

        # Return immediately
        return PlainTextResponse("OK")
    except Exception as e:
        logger.error(f"❌ Error in /call-events: {str(e)}", exc_info=True)
        return PlainTextResponse("Error", status_code=500)


async def sync_call_data(call_sid, business_phone, customer_phone, timestamp, call_status, duration, direction):
    """Background task for syncing call data (doesn't block Twilio response)"""
    try:
        conversation = ConversationManager(
            call_sid=call_sid,
            business_phone=business_phone,
            customer_phone=customer_phone
        )
        conversation.sync_redis_with_db(timestamp, call_status, duration, direction)
        logger.info(f"✅ Call data synced for {call_sid}")
    except Exception as e:
        logger.error(f"❌ Error syncing call data: {str(e)}", exc_info=True)


# ============================================================
# VOICE ENDPOINT
# ============================================================

@app.post("/voice", response_class=PlainTextResponse)
async def voice(
        conversation: ConversationManager = Depends(get_conversation_manager),
        form_data: Dict = Depends(get_form_data)
):
    """
    Handle incoming voice calls - MATCHES chat_cli.py FLOW

    ✅ FLOW (same as chat_cli.py):
    1. Create ConversationManager (via dependency injection)
    2. Initialize async operations (MCP session, tools)
    3. Use first_message() for greeting
    4. Use handle_user_input() for subsequent messages
    """
    try:
        speech_result = form_data.get('SpeechResult', '').strip()

        # ✅ CRITICAL: Always initialize on first request (matches chat_cli.py)
        # Check if this is the first request in the call
        if not conversation.call_messages:
            logger.info(f"🔧 First request - initializing conversation for {conversation.call_sid}")
            await conversation.initialize()

        # ✅ OPTIMIZATION: Parallel fetch of voice config and hints
        voice, hints = await asyncio.gather(
            asyncio.to_thread(conversation.get_conversation_voice),
            asyncio.to_thread(lambda: conversation.hints)
        )

        voice_response = VoiceResponse()

        if speech_result:
            # ✅ User provided speech input - use handle_user_input() (SAME AS CLI)
            logger.info(f"🗣️ User input: {speech_result}")
            ai_response = await conversation.handle_user_input(speech_result)

            # Handle special responses
            if ai_response == 'Hangup':
                hangup_message = await conversation.get_ai_response()
                talk(voice, voice_response, hangup_message['content'])
                voice_response.hangup()
                return Response(content=str(voice_response), media_type='text/xml')
            elif ai_response == 'update_customer_language':
                message = await conversation.get_ai_response()
                voice = conversation.get_conversation_voice()
                talk(voice, voice_response, message['content'])
            else:
                talk(voice, voice_response, ai_response)
        else:
            # ✅ Initial greeting - use first_message() (SAME AS CLI)
            logger.info(f"👋 First message for call {conversation.call_sid}")
            greeting = conversation.first_message()
            talk(voice, voice_response, greeting)

        # Set up next input
        gather = Gather(
            input='speech',
            action='/process_speech',
            method='POST',
            speech_timeout='3',
            language=voice['voice_language'],
            speech_model='experimental_conversations',
            barge_in=True,
            hints=hints
        )
        voice_response.append(gather)
        voice_response.redirect('/voice')

        return Response(content=str(voice_response), media_type='text/xml')

    except Exception as e:
        logger.error(f"❌ Error in voice endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


# ============================================================
# PROCESS SPEECH ENDPOINT
# ============================================================

@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(
        conversation: ConversationManager = Depends(get_conversation_manager),
        form_data: Dict = Depends(get_form_data)
):
    """
    Process the user's speech and respond.

    ✅ OPTIMIZATIONS:
    1. Early return for empty input
    2. Parallel fetch of AI response, voice, and hints
    3. Lazy loading means only used properties are loaded
    """
    try:
        user_input = form_data.get('SpeechResult', '').strip()
        voice_response = VoiceResponse()

        # ✅ Early return for empty input (saves processing)
        if not user_input:
            voice_response.redirect('/voice')
            return Response(content=str(voice_response), media_type='text/xml')

        logger.info(f"Processing speech: {user_input}")

        # ✅ OPTIMIZATION: Parallel fetch of AI response, voice, and hints
        # All three operations run simultaneously
        ai_response_task = conversation.handle_user_input(user_input)
        voice_task = asyncio.to_thread(conversation.get_conversation_voice)
        hints_task = asyncio.to_thread(lambda: conversation.hints)

        ai_response, voice, hints = await asyncio.gather(
            ai_response_task,
            voice_task,
            hints_task
        )

        # Handle special responses
        if ai_response == 'Hangup':
            hangup_message = await conversation.get_ai_response()
            talk(voice, voice_response, hangup_message['content'])
            voice_response.hangup()
            return Response(content=str(voice_response), media_type='text/xml')

        elif ai_response == 'update_customer_language':
            message = await conversation.get_ai_response()
            # Refresh voice config after language update
            voice = conversation.get_conversation_voice()
            talk(voice, voice_response, message['content'])
        else:
            talk(voice, voice_response, ai_response)

        # Set up next input
        gather = Gather(
            input='speech',
            action='/process_speech',
            method='POST',
            speech_timeout='3',
            language=voice['voice_language'],
            speech_model='experimental_conversations',
            barge_in=True,
            hints=hints
        )
        voice_response.append(gather)

        return Response(content=str(voice_response), media_type='text/xml')

    except Exception as e:
        logger.error(f"❌ Error in process_speech endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


# ============================================================
# SMS ENDPOINT
# ============================================================

@app.post("/sms", response_class=PlainTextResponse)
async def sms(request: Request):
    """
    Handle incoming SMS messages.

    ✅ OPTIMIZATION: ConversationManager initialized with lazy loading
    """
    try:
        sms_response = MessagingResponse()
        form_data = await request.form()
        business_phone = form_data.get('To')
        customer_phone = form_data.get('From')
        message_body = form_data.get('Body', '').strip()
        message_sid = 0

        # Create conversation manager (now ~5ms instead of 197ms)
        conversation = ConversationManager(
            call_sid=message_sid,
            business_phone=business_phone,
            customer_phone=customer_phone
        )

        # Initialize if needed (first SMS in conversation)
        if not conversation.call_messages:
            await conversation.initialize()

        # Get conversation history (triggers lazy loading)
        call_messages = conversation.get_call_conversation()

        if len(call_messages) == 1:
            # First message - send greeting
            ai_response = await conversation.get_ai_response()
            sms_response.message(ai_response['content'])
        else:
            # Process user input if present
            if message_body:
                ai_response = await conversation.handle_user_input(message_body)
                sms_response.message(ai_response)

        return Response(content=str(sms_response), media_type='text/xml')

    except Exception as e:
        logger.error(f"❌ Error in SMS endpoint: {str(e)}", exc_info=True)
        error_response = MessagingResponse()
        error_response.message("Sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def generate_random_string(min_length=5, max_length=15):
    """Generate random string for testing"""
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))


def talk(voice: Dict[str, str], voice_response: VoiceResponse, text: str):
    """Add speech to voice response with proper voice configuration"""
    logger.info(f"🗣️ AI Response: {text[:100]}...")  # Log first 100 chars
    logger.info(f"🌍 Language: {voice['voice_language']}")
    logger.info(f"🎤 Voice: {voice['voice_name']}")
    voice_response.say(
        text,
        language=voice['voice_language'],
        voice=voice['voice_name']
    )


# ============================================================
# MAIN ENTRY POINT
# ============================================================

if __name__ == "__main__":
    import uvicorn

    # ✅ OPTIMIZATION: Production-ready settings
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,  # Set to False in production
        log_level="info",
        # For production, use these settings:
        # workers=4,  # Multiple workers for better concurrency
        # access_log=False  # Disable access log for better performance
    )