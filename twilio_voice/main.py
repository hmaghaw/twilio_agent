import logging
import os
import json
import httpx
import requests
from typing import Dict, Any, Optional
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.rest import Client
from dotenv import load_dotenv
from conversation_manager.conversation_manager import ConversationManager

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


@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot is running"}

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Handle incoming voice calls"""
    try:
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')

        # Get call metadata and initialize conversation manager
        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone, customer_phone=customer_phone)
        ai_response= await conversation.get_ai_reponse()

        response = VoiceResponse()
        response.say(ai_response)

        # Check for speech input from the user
        if 'SpeechResult' in form_data:
            user_input = form_data['SpeechResult']

            if user_input.strip():
                ai_response = await conversation.process_user_input(user_input)
                response.say(ai_response)
        
        # Set up next input
        gather = Gather(
            input='speech',
            action='/process_speech',
            method='POST',
            speech_timeout='auto',
            speech_model='experimental_conversations',
            enhanced=True
        )
        response.append(gather)
        response.redirect('/voice')
        
        return Response(content=str(response), media_type='text/xml')
    except Exception as e:
        logger.error(f"Error in voice endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')

@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(request: Request):
    """Process the user's speech and respond"""
    try:
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        business_phone = form_data.get('Called')
        customer_phone = form_data.get('Caller')
        user_input = form_data.get('SpeechResult', '').strip()
        
        response = VoiceResponse()
        
        if not user_input:
            response.say("I didn't catch that. Could you please repeat?")
            response.redirect('/voice')
            return Response(content=str(response), media_type='text/xml')
        
        # Initialize conversation manager
        conversation = ConversationManager(call_sid=call_sid, business_phone=business_phone, customer_phone=customer_phone)
        
        ai_response = await conversation.process_user_input(user_input)
        # Convert the AI response to speech
        response.say(ai_response)
        
        # Set up next input
        gather = Gather(
            input='speech',
            action='/process_speech',
            method='POST',
            speech_timeout='auto',
            speech_model='experimental_conversations',
            enhanced=True
        )
        response.append(gather)
        
        # If no response, end the call
        hangup_message = "Thank you for calling. Goodbye!"
        response.say(hangup_message)
        await conversation.add_call_conversation(call_sid=call_sid, role="assistant", content=hangup_message)
        response.hangup()
        
        return Response(content=str(response), media_type='text/xml')
    except Exception as e:
        logger.error(f"Error in process_speech endpoint: {str(e)}", exc_info=True)
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)