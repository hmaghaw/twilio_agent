from fastapi import FastAPI, Form, Request, Response
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.rest import Client
import os
from dotenv import load_dotenv
from openai import OpenAI
import datetime
from typing import Dict, Any

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# Initialize OpenAI client
openai_client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

# Initialize Twilio client
twilio_client = Client(os.getenv('TWILIO_ACCOUNT_SID'), os.getenv('TWILIO_AUTH_TOKEN'))

def get_ai_response(prompt: str) -> str:
    """Get response from OpenAI"""
    try:
        response = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "You are a helpful assistant. Keep responses concise and suitable for voice."},
                {"role": "user", "content": prompt}
            ]
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"I'm sorry, I encountered an error: {str(e)}"

@app.get("/")
async def home():
    return {"message": "Twilio Voice Bot is running"}

@app.post("/voice", response_class=PlainTextResponse)
async def voice(request: Request):
    """Handle incoming voice calls"""
    response = VoiceResponse()
    
    # Start with a greeting
    response.say("Hello! I'm your AI assistant. How can I help you today?")
    
    # Use <Gather> to collect user input
    gather = Gather(
        input='speech',
        action='/process_speech',
        method='POST',
        speech_timeout='auto',
        speech_model='experimental_conversations',
        enhanced=True
    )
    response.append(gather)
    
    # If the user doesn't say anything, redirect to the same URL
    response.redirect('/voice')
    
    return Response(content=str(response), media_type='text/xml')

@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(SpeechResult: str = Form(...)):
    """Process the user's speech and respond"""
    response = VoiceResponse()
    
    if not SpeechResult.strip():
        response.say("I didn't catch that. Could you please repeat?")
        response.redirect('/voice')
        return Response(content=str(response), media_type='text/xml')
    
    # Get AI response
    ai_response = get_ai_response(SpeechResult)
    
    # Convert the AI response to speech
    response.say(ai_response)
    
    # Ask if the user needs anything else
    gather = Gather(
        input='speech',
        action='/process_speech',
        method='POST',
        speech_timeout='auto',
        speech_model='experimental_conversations',
        enhanced=True
    )
    gather.say("Is there anything else I can help you with?")
    response.append(gather)
    
    # If no response, end the call
    response.say("Thank you for calling. Goodbye!")
    response.hangup()
    
    return Response(content=str(response), media_type='text/xml')

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
