import logging
import os
import json
import httpx
import requests
from typing import Dict, Any, Optional
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.twiml.messaging_response import MessagingResponse
from twilio.rest import Client
from dotenv import load_dotenv
from conversation_manager.conversation_manager import ConversationManager
import random
import string

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# Initialize Twilio client
twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'),
    os.getenv('TWILIO_AUTH_TOKEN')
)

# Store conversation managers per call (to maintain state across requests)
# This simulates the persistent conversation object in chat_cli.py
conversation_store = {}


@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot is running"}


@app.post("/call-events", response_class=PlainTextResponse)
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


@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """
    Handle incoming voice calls

    MATCHES chat_cli.py FLOW:
    1. Create/get ConversationManager
    2. await conversation.initialize() (ONCE per call)
    3. Print conversation.first_message() (for first message)
    4. await conversation.handle_user_input() (for subsequent messages)
    5. Check if 'Hangup'
    """
    try:
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        speech_result = form_data.get('SpeechResult', '').strip()

        # Get or create conversation (simulates persistent object in CLI)
        if call_sid not in conversation_store:
            logger.info(f"🆕 Creating new conversation for call {call_sid}")
            conversation = ConversationManager(
                call_sid=call_sid,
                business_phone=business_phone,
                customer_phone=customer_phone
            )
            # MATCHES CLI: await conversation.initialize()
            await conversation.initialize()
            conversation_store[call_sid] = conversation
        else:
            logger.info(f"♻️ Reusing existing conversation for call {call_sid}")
            conversation = conversation_store[call_sid]

        # MATCHES CLI: voice = conversation.get_conversation_voice()
        voice = conversation.get_conversation_voice()
        hints = conversation.hints

        voice_response = VoiceResponse()

        # MATCHES CLI FLOW:
        # if first message: print(conversation.first_message())
        # else: ai_response = await conversation.handle_user_input(user_input)

        if not speech_result:
            # First message - MATCHES CLI: print(conversation.first_message())
            logger.info(f"👋 First message for call {call_sid}")
            greeting = conversation.first_message()
            talk(voice, voice_response, greeting)
        else:
            # User provided speech - MATCHES CLI: await conversation.handle_user_input(user_input)
            logger.info(f"🗣️ User input: {speech_result}")
            ai_response = await conversation.handle_user_input(speech_result)

            # MATCHES CLI: if ai_response == 'Hangup':
            if ai_response == 'Hangup':
                logger.info("🔚 Hangup requested")
                hangup_message = await conversation.get_ai_response()
                talk(voice, voice_response, hangup_message['content'])
                voice_response.hangup()
                return Response(content=str(voice_response), media_type='text/xml')
            elif ai_response == 'update_customer_language':
                logger.info("🌍 Language update requested")
                message = await conversation.get_ai_response()
                voice = conversation.get_conversation_voice()
                talk(voice, voice_response, message['content'])
            else:
                # Regular response
                talk(voice, voice_response, ai_response)

        # Set up next input (Gather)
        gather = Gather(
            input='speech',
            action='/voice',  # Changed to /voice to keep using same endpoint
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
        logger.error(f"❌ Error in voice endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(request: Request):
    """
    Alternative endpoint for processing speech (if needed for backward compatibility)
    Redirects to /voice endpoint which now handles everything
    """
    try:
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        user_input = form_data.get('SpeechResult', '').strip()

        if not user_input:
            voice_response = VoiceResponse()
            voice_response.redirect('/voice')
            return Response(content=str(voice_response), media_type='text/xml')

        logger.info(f"📝 Processing speech: {user_input}")

        # Get or create conversation
        if call_sid not in conversation_store:
            conversation = ConversationManager(
                call_sid=call_sid,
                business_phone=business_phone,
                customer_phone=customer_phone
            )
            await conversation.initialize()
            conversation_store[call_sid] = conversation
        else:
            conversation = conversation_store[call_sid]

        voice = conversation.get_conversation_voice()
        hints = conversation.hints

        voice_response = VoiceResponse()

        # MATCHES CLI: ai_response = await conversation.handle_user_input(user_input)
        ai_response = await conversation.handle_user_input(user_input)

        # MATCHES CLI: if ai_response == 'Hangup':
        if ai_response == 'Hangup':
            logger.info("🔚 Hangup requested")
            hangup_message = await conversation.get_ai_response()
            talk(voice, voice_response, hangup_message['content'])
            voice_response.hangup()
            return Response(content=str(voice_response), media_type='text/xml')
        elif ai_response == 'update_customer_language':
            logger.info("🌍 Language update requested")
            message = await conversation.get_ai_response()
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
        try:
            if call_sid in conversation_store:
                voice = conversation_store[call_sid].get_conversation_voice()
                talk(voice, error_response, "I'm sorry, something went wrong. Please try again later.")
            else:
                error_response.say("I'm sorry, something went wrong. Please try again later.")
        except:
            error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


@app.post("/sms", response_class=PlainTextResponse)
async def sms(request: Request):
    """Handle incoming SMS messages"""
    try:
        sms_response = MessagingResponse()
        form_data = await request.form()
        business_phone = form_data.get('To')
        customer_phone = form_data.get('From')
        message_body = form_data.get('Body', '').strip()
        message_sid = f"SMS_{generate_random_string()}"

        # Get or create conversation
        if message_sid not in conversation_store:
            conversation = ConversationManager(
                call_sid=message_sid,
                business_phone=business_phone,
                customer_phone=customer_phone
            )
            await conversation.initialize()
            conversation_store[message_sid] = conversation
        else:
            conversation = conversation_store[message_sid]

        call_messages = conversation.get_call_conversation()

        if len(call_messages) == 1:
            # First message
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


def generate_random_string(min_length=5, max_length=15):
    """Generate random string"""
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))


def talk(voice, voice_response, text):
    """Add speech to voice response"""
    logger.info(f"🗣️ Response: {text[:100]}...")
    logger.info(f"🌍 Language: {voice['voice_language']}")
    logger.info(f"🎤 Voice: {voice['voice_name']}")
    voice_response.say(text, language=voice['voice_language'], voice=voice['voice_name'])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)