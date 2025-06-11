from fastapi import FastAPI, Form, Request, Response, HTTPException
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.rest import Client
import os
import httpx
import json
import requests
from dotenv import load_dotenv
from openai import OpenAI
from typing import Dict, List, Any, Optional
from tools import find_current_time, find_current_weather

# Load environment variables
load_dotenv()

# Initialize FastAPI app
app = FastAPI()

# Initialize OpenAI client with custom HTTP client
openai_client = OpenAI(
    api_key=os.getenv('OPENAI_API_KEY'),
    http_client=httpx.Client(
        timeout=60.0,
        follow_redirects=True
    )
)

# Initialize Twilio client
twilio_client = Client(
    os.getenv('TWILIO_ACCOUNT_SID'), 
    os.getenv('TWILIO_AUTH_TOKEN')
)

# In-memory storage for conversation history
conversation_histories = {}

def get_conversation_history(call_sid: str) -> List[Dict[str, str]]:
    """Get or initialize conversation history for a call"""
    if call_sid not in conversation_histories:
        # Read system prompt from file

        with open('prompts/system_prompt.txt', 'r') as f:
            system_prompt = f.read().strip()

        conversation_histories[call_sid] = [
            {
                "role": "system", 
                "content": system_prompt
            }
        ]
    return conversation_histories[call_sid]



from api_tools import (
    create_appointment,
    search_appointments,
    update_appointment,
    cancel_appointment,
    check_availability,
    get_business_messages,
    create_customer,
    find_or_create_customer,
    update_customer,
    get_business_by_phone,
    get_business_services,
    create_call_history
)

async def handle_function_call(function_name: str, function_args: dict) -> str:
    """Handle function calls for appointment and customer management"""
    try:
        if function_name == "create_appointment":
            return create_appointment(**function_args)
        elif function_name == "search_appointments":
            return search_appointments(**function_args)
        elif function_name == "update_appointment":
            return update_appointment(**function_args)
        elif function_name == "cancel_appointment":
            return cancel_appointment(**function_args)
        elif function_name == "check_availability":
            return check_availability(**function_args)
        elif function_name == "get_business_greeting":
            return get_business_greeting(**function_args)
        elif function_name == "create_customer":
            return create_customer(**function_args)
        elif function_name == "find_or_create_customer":
            return find_or_create_customer(**function_args)
        elif function_name == "update_customer":
            return update_customer(**function_args)
        else:
            return f"Function {function_name} is not supported."
    except Exception as e:
        return f"Error executing function {function_name}: {str(e)}"

async def get_ai_response(conversation_history: List[Dict[str, Any]]) -> str:
    """Get response from OpenAI with function calling"""
    try:
        functions = [
            {
                "name": "find_current_time",
                "description": "Get the current date and time",
                "parameters": {"type": "object", "properties": {}}
            },
            {
                "name": "find_current_weather",
                "description": "Get the current weather in a given location",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "location": {
                            "type": "string",
                            "description": "The city and state, e.g. San Francisco, CA"
                        }
                    },
                    "required": ["location"]
                }
            }
        ]

        response = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=conversation_history,
            functions=functions,
            function_call="auto",
            temperature=0.7,
            max_tokens=150
        )

        response_message = response.choices[0].message

        # Check if the model wants to call a function
        if hasattr(response_message, 'function_call') and response_message.function_call:
            function_name = response_message.function_call.name
            function_args = json.loads(response_message.function_call.arguments)
            
            # Call the function
            function_response = await handle_function_call(function_name, function_args)
            
            # Add the function response to the conversation
            conversation_history.append({
                "role": "assistant",
                "content": None,
                "function_call": {
                    "name": function_name,
                    "arguments": json.dumps(function_args)
                }
            })
            
            conversation_history.append({
                "role": "function",
                "name": function_name,
                "content": function_response
            })
            
            # Get a new response with the function's output
            second_response = openai_client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=conversation_history,
                temperature=0.7,
                max_tokens=150
            )
            
            return second_response.choices[0].message.content
        
        return response_message.content
        
    except Exception as e:
        return f"I'm sorry, I encountered an error: {str(e)}"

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

        result = find_or_create_customer(customer_phone=customer_phone, business_phone=business_phone)
        customer_id = result['customer_id']
        email = result['email']
        first_name = result['first_name']
        last_name = result['last_name']
        result = get_business_by_phone(business_phone=business_phone)
        business_id = result['business_id']
        business_name = result['name']  # Add this line to get the business name from the result of get_business_by_phoneu

        result = get_business_messages(business_id=business_id)
        messages = result['messages']  # Assuming the response still contains greeting_text

        result = get_business_services(business_id=business_id)
        services = result['services']  # Add this line to get the services from the result of get_business_servicese

        meta = {"business":{
            "business_id":business_id,
            "business_phone":business_phone,
            "business_name": business_name,
            },
            "services":services,
            "messages":messages,
            "customer":{
                "customer_id":customer_id,
                "first_name":first_name,
                "last_name":last_name,
                "email":email
            }
        }
        request_body = {
            "call_sid": call_sid,
            "meta": meta
        }
        
        # Create call history entry
        call_history_result = create_call_history(request_body)
        

        # Get or initialize conversation history
        conversation_history = get_conversation_history(call_sid)
        response = VoiceResponse()
        
        # Check if this is the first interaction
        if len(conversation_history) <= 1:  # Only system message exists
            greeting = "Hello! I'm your AI assistant. How can I help you today?"
            response.say(greeting)
            conversation_history.append({"role": "assistant", "content": greeting})
        
        # Check for speech input from the user
        if 'SpeechResult' in form_data:
            user_message = form_data['SpeechResult']
            if user_message.strip():
                conversation_history.append({"role": "user", "content": user_message})
                
                # Get AI response with conversation context and function calling
                ai_response = await get_ai_response(conversation_history)
                conversation_history.append({"role": "assistant", "content": ai_response})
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
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')

@app.post("/process_speech", response_class=PlainTextResponse)
async def process_speech(request: Request):
    """Process the user's speech and respond"""
    try:
        form_data = await request.form()
        call_sid = form_data.get('CallSid', 'default')
        speech_result = form_data.get('SpeechResult', '').strip()
        
        response = VoiceResponse()
        
        if not speech_result:
            response.say("I didn't catch that. Could you please repeat?")
            response.redirect('/voice')
            return Response(content=str(response), media_type='text/xml')
        
        # Get conversation history
        conversation_history = get_conversation_history(call_sid)
        conversation_history.append({"role": "user", "content": speech_result})
        
        # Get AI response with conversation context and function calling
        ai_response = await get_ai_response(conversation_history)
        conversation_history.append({"role": "assistant", "content": ai_response})
        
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
    except Exception as e:
        error_response = VoiceResponse()
        error_response.say("I'm sorry, something went wrong. Please try again later.")
        return Response(content=str(error_response), media_type='text/xml')

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("twilio_voice_bot:app", host="0.0.0.0", port=8000, reload=True)