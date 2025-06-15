import logging
import os
import json
import httpx
import requests
import openai
from functools import lru_cache
from typing import Dict, List, Any, Optional, Union
from fastapi import FastAPI, Form, Request, Response, HTTPException
from fastapi.responses import PlainTextResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.rest import Client
from dotenv import load_dotenv
from openai import OpenAI
from ai_tools import (
    create_appointment,
    search_appointments,
    update_appointment,
    cancel_appointment,
    check_availability,
    update_customer
)

# Constants
MODEL_NAME = "gpt-4o-mini"
MAX_TOKENS = 150
TEMPERATURE = 0.7
MAX_RETRIES = 3
TIMEOUT_SECONDS = 30

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)
from utility import (
    get_call_meta,
    add_call_conversation,
    get_call_conversation,
    upsert_customer
)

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

def initiate_system_prompt(call_sid):
    with open('prompts/system_prompt.txt', 'r') as f:
        system_prompt = f.read().strip()

    add_call_conversation(call_sid=call_sid, role="system", content=system_prompt)

async def handle_function_call(function_name: str, function_args: dict) -> str:
    """
    Handle function calls for appointment and customer management
    
    Args:
        function_name: Name of the function to call
        function_args: Dictionary of arguments to pass to the function
        
    Returns:
        str: JSON string containing the function response or error message
    """
    try:
        # Log the function call
        print(f"Calling function: {function_name} with args: {function_args}")
        
        # Handle each function
        if function_name == "search_appointments":
            result = search_appointments(**function_args)
        elif function_name == "check_availability":
            result = check_availability(**function_args)
        elif function_name == "create_appointment":
            # Ensure required fields are present
            required = ['service_id', 'start_time']
            missing = [field for field in required if field not in function_args]
            if missing:
                return f"Error: Missing required fields: {', '.join(missing)}"
            result = create_appointment(**function_args)
        elif function_name == "update_appointment":
            if 'appointment_id' not in function_args:
                return "Error: appointment_id is required"
            result = update_appointment(**function_args)
        elif function_name == "cancel_appointment":
            if 'appointment_id' not in function_args:
                return "Error: appointment_id is required"
            result = cancel_appointment(**function_args)
        elif function_name == "update_customer":
            if 'customer_id' not in function_args:
                return "Error: customer_id is required"
            result = update_customer(**function_args)
        else:
            return json.dumps({"error": f"Function {function_name} is not supported"})
        
        # Convert result to string if it's not already
        if not isinstance(result, (str, bytes, bytearray)):
            result = json.dumps(result, default=str)
            
        print(f"Function {function_name} executed successfully. Result: {result}")
        return result
        
    except Exception as e:
        error_msg = f"Error executing function {function_name}: {str(e)}"
        print(error_msg)
        return json.dumps({"error": error_msg})

@lru_cache(maxsize=1)
def load_functions() -> list:
    """
    Load functions from JSON configuration file with caching.
    
    Returns:
        list: List of function definitions
        
    Raises:
        FileNotFoundError: If the functions config file is not found
        ValueError: If the JSON in the config file is invalid
    """
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        config_path = os.path.join(current_dir, 'config', 'functions.json')
        
        with open(config_path, 'r') as f:
            return json.load(f)
    except FileNotFoundError as e:
        logger.error(f"Functions configuration file not found: {e}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in functions configuration: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error loading functions: {e}")
        raise

async def get_ai_response(call_sid: str) -> str:
    """
    Get response from OpenAI with function calling and error handling.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        str: The AI's response or an error message
    """
    try:
        # Get conversation history
        conversation_history = get_call_conversation(call_sid=call_sid)
        if not conversation_history:
            logger.error(f"No conversation history found for call_sid: {call_sid}")
            return "I'm sorry, I couldn't retrieve our conversation history."

        # Load functions with caching
        functions = load_functions()
        
        # First API call - get initial response or function call
        try:
            response = openai_client.chat.completions.create(
                model=MODEL_NAME,
                messages=conversation_history,
                functions=functions,
                function_call="auto",
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                timeout=TIMEOUT_SECONDS
            )
        except openai.APITimeoutError:
            logger.error("OpenAI API request timed out")
            return "I'm having trouble connecting to the AI service. Please try again."
        except openai.APIError as e:
            logger.error(f"OpenAI API error: {str(e)}")
            return "I'm experiencing technical difficulties. Please try again later."

        response_message = response.choices[0].message

        # Check if function call is needed
        if not hasattr(response_message, 'function_call') or not response_message.function_call:
            return response_message.content or "I didn't get a response. Please try again."

        # Handle function call
        function_name = response_message.function_call.name
        try:
            function_args = json.loads(response_message.function_call.arguments)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse function arguments: {e}")
            return "I encountered an error processing your request."

        # Log the function call
        logger.info(f"Calling function: {function_name} with args: {function_args}")
        
        try:
            function_response = await handle_function_call(function_name, function_args)
        except Exception as e:
            logger.error(f"Error in handle_function_call: {str(e)}")
            return "I encountered an error while processing your request."

        # Add function call and response to conversation history
        add_call_conversation(
            call_sid=call_sid,
            role="assistant",
            content=None,
            function_call={"name": function_name, "arguments": json.dumps(function_args)}
        )
        
        add_call_conversation(
            call_sid=call_sid,
            role="function",
            content=function_response,
            function_name=function_name
        )

        # Second API call - get final response with function result
        try:
            conversation_history = get_call_conversation(call_sid=call_sid)
            second_response = await openai_client.chat.completions.create(
                model=MODEL_NAME,
                messages=conversation_history,
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
                timeout=TIMEOUT_SECONDS
            )
            return second_response.choices[0].message.content or "I didn't get a response."
            
        except Exception as e:
            logger.error(f"Error in second OpenAI API call: {str(e)}")
            return "I received your information but had trouble processing it. Let's try something else."

    except Exception as e:
        logger.error(f"Unexpected error in get_ai_response: {str(e)}", exc_info=True)
        return "I'm sorry, I encountered an unexpected error. Please try again."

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

        call_meta = get_call_meta(call_sid, business_phone, customer_phone)


        # Get or initialize conversation history
        initiate_system_prompt(call_sid)
        greeting = await get_ai_response(call_sid=call_sid)
        response = VoiceResponse()
        
        # Check if this is the first interaction
        #if len(conversation_history) <= 1:  # Only system message exists
        #greeting = "Hello! I'm your AI assistant. How can I help you today?"
        response.say(greeting)
        add_call_conversation(call_sid=call_sid, role="assistant", content=greeting)
        
        # Check for speech input from the user
        if 'SpeechResult' in form_data:
            user_message = form_data['SpeechResult']
            if user_message.strip():
                add_call_conversation(call_sid=call_sid, role="user", content=user_message)
                
                # Get AI response with conversation context and function calling
                ai_response = await get_ai_response(call_sid)
                add_call_conversation(call_sid=call_sid, role="assistant", content=ai_response)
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

        add_call_conversation(call_sid=call_sid, role="user", content=speech_result)
        
        # Get AI response with conversation context and function calling
        ai_response = await get_ai_response(call_sid)
        add_call_conversation(call_sid=call_sid, role="assistant", content=ai_response)
        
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
        #gather.say("Is there anything else I can help you with?")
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
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)