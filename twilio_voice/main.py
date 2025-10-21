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
# from conversation_manager.call_meta import CallMeta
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
#HINTS = "Earl Grey, Peppermint, Green Tea, Orange Pecko, London Fog, Chocolate Chip, Fruit Covered, Berry Twist, Rosaria, Brazillian Lemonade, Peach Breeze, Mango Sunrise, Fudge Brownie, Caramel & Salted Nuts, Banana Strawberry Split, Hazelnut Iced Macchiato, Caramel Iced Macchiato, Iced Macchiato, Latte Macchiato, Flat White, Cappuccino, Americano, Black Coffee, Espresso Macchiato, Espresso, Nutella Classic, Pistachio, Brownie Topped, Full of Fruit, Lotus, Oreo, Strawberry Banana, Bueno, Tea, Pancakes, Mocktails, Ice Cream Sunday, Coffee, Belgian Waffles, Crepe"

@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot is running"}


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


@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Handle incoming voice calls"""
    try:
        voice_response = VoiceResponse()
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')

        # Get call metadata and initialize conversation manager
        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                           customer_phone=customer_phone)
        hints = conversation.hints
        voice = conversation.get_conversation_voice()
        if voice['voice_language'] == 'ar-AE':
            voice['voice_language'] = 'arb'
            voice['voice_name'] = 'Polly.Zeina'
        ai_response = await conversation.get_ai_response()

        # voice_response.say(ai_response['content'])
        talk(voice, voice_response, ai_response['content'])
        # Check for speech input from the user
        if 'SpeechResult' in form_data:
            user_input = form_data['SpeechResult']
            if user_input.strip():
                print(user_input)
                ai_response = await conversation.handle_user_input(user_input)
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
        voice_response.redirect('/voice')

        return Response(content=str(voice_response), media_type='text/xml')
    except Exception as e:
        logger.error(f"Error in voice endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(request: Request):
    """Process the user's speech and respond"""
    try:
        voice_response = VoiceResponse()
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        user_input = form_data.get('SpeechResult', '').strip()

        if not user_input:
            voice_response.redirect('/voice')
            return Response(content=str(voice_response), media_type='text/xml')
        print(user_input)
        # Initialize conversation manager
        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone,
                                           customer_phone=customer_phone)
        hints = conversation.hints
        voice = conversation.get_conversation_voice()
        if voice['voice_language'] == 'ar-AE':
            voice['voice_language'] = 'arb'
            voice['voice_name'] = 'Polly.Zeina'
        ai_response = await conversation.handle_user_input(user_input)
        if ai_response == 'Hangup':
            hangup_message = await conversation.get_ai_response()
            talk(voice, voice_response, hangup_message['content'])
            voice_response.hangup()
        elif ai_response == 'update_customer_language':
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

        # If no response, end the call
        # hangup_message = "Thank you for calling. Goodbye!"
        # talk(voice, voice_response, hangup_message)

        return Response(content=str(voice_response), media_type='text/xml')
    except Exception as e:
        logger.error(f"Error in process_speech endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        # error_response.say("I'm sorry, something went wrong. Please try again later.")
        talk(voice, error_response, "I'm sorry, something went wrong. Please try again later.")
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

        # call_meta = CallMeta()
        # try:
        #     message_sid = call_meta.get_sms_sid(business_phone=business_phone, customer_phone=customer_phone, expiry_minutes=10)
        # except Exception as e:
        #     message_sid ="dummy-"+generate_random_string(15,15)
        #     conversation = ConversationManager(call_sid=message_sid, business_phone=business_phone,
        #                                        customer_phone=customer_phone)
        #     message_sid = call_meta.get_sms_sid(business_phone=business_phone, customer_phone=customer_phone,
        #                                         expiry_minutes=10)
        message_sid = 0
        # Get SMS metadata and initialize conversation manager
        conversation = ConversationManager(call_sid=message_sid, business_phone=business_phone,
                                           customer_phone=customer_phone)
        call_messages = conversation.get_call_conversation()
        if len(call_messages) == 1:
            ai_response = await conversation.get_ai_response()
            sms_response.message(ai_response['content'])
            # return Response(content=str(sms_response), media_type='text/xml')
        else:
            # Process user input if present
            if message_body:
                ai_response = await conversation.handle_user_input(message_body)
                sms_response.message(ai_response)

        return Response(content=str(sms_response), media_type='text/xml')
    except Exception as e:
        logger.error(f"Error in SMS endpoint: {str(e)}", exc_info=True)
        error_response = MessagingResponse()
        error_response.message("Sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')


def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))


def talk(voice, voice_response, text):
    logger.info(f"text: {text}")
    logger.info(f"text: {voice['voice_language']}")
    logger.info(f"text: {voice['voice_name']}")
    voice_response.say(text, language=voice['voice_language'], voice=voice['voice_name'])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)