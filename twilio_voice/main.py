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
from typing import Dict, List, Any, Optional, Union
from ai_tools import (
    create_appointment,
    search_appointments,
    update_appointment,
    cancel_appointment,
    check_availability,
    update_customer
)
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

async def get_ai_response(call_sid) -> str:
    """Get response from OpenAI with function calling"""
    conversation_history = get_call_conversation(call_sid=call_sid)
    try:
        functions = [
            # Appointment functions
            {
                "name": "search_appointments",
                "description": "Search for appointments based on various criteria",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "business_id": {
                            "type": "integer",
                            "description": "ID of the business to filter by"
                        },
                        "customer_id": {
                            "type": "integer",
                            "description": "ID of the customer to filter by"
                        },
                        "start_date": {
                            "type": "string",
                            "format": "date",
                            "description": "Start date for filtering (YYYY-MM-DD)"
                        },
                        "end_date": {
                            "type": "string",
                            "format": "date",
                            "description": "End date for filtering (YYYY-MM-DD)"
                        },
                        "status": {
                            "type": "string",
                            "description": "Status to filter by (e.g., 'confirmed', 'cancelled')"
                        }
                    }
                }
            },
            {
                "name": "check_availability",
                "description": "Check available appointment slots for a service",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "service_id": {
                            "type": "integer",
                            "description": "ID of the service to check availability for"
                        },
                        "date": {
                            "type": "string",
                            "format": "date",
                            "description": "Date to check availability for (YYYY-MM-DD)"
                        }
                    },
                    "required": ["business_phone", "service_id", "date"]
                }
            },
            {
                "name": "create_appointment",
                "description": "Book a new appointment",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "service_id": {
                            "type": "integer",
                            "description": "ID of the service"
                        },
                        "start_time": {
                            "type": "string",
                            "format": "date-time",
                            "description": "Start time of the appointment in ISO 8601 format"
                        },
                        "notes": {
                            "type": "string",
                            "description": "Additional notes for the appointment"
                        }
                    },
                    "required": ["business_id", "customer_id", "service_id", "start_time"]
                }
            },
            {
                "name": "update_appointment",
                "description": "Update an existing appointment",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "appointment_id": {
                            "type": "integer",
                            "description": "ID of the appointment to update"
                        },
                        "start_time": {
                            "type": "string",
                            "format": "date-time",
                            "description": "New start time in ISO 8601 format"
                        },
                        "status": {
                            "type": "string",
                            "enum": ["scheduled", "completed", "cancelled", "no_show"],
                            "description": "New status of the appointment"
                        },
                        "notes": {
                            "type": "string",
                            "description": "Additional notes or updates"
                        }
                    },
                    "required": ["appointment_id"]
                }
            },
            {
                "name": "cancel_appointment",
                "description": "Cancel an existing appointment",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "appointment_id": {
                            "type": "integer",
                            "description": "ID of the appointment to cancel"
                        },
                        "reason": {
                            "type": "string",
                            "description": "Reason for cancellation"
                        }
                    },
                    "required": ["appointment_id"]
                }
            },
            # Customer functions
            {
                "name": "update_customer",
                "description": "Update customer information",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "first_name": {
                            "type": "string",
                            "description": "Customer's first name"
                        },
                        "last_name": {
                            "type": "string",
                            "description": "Customer's last name"
                        },
                        "email": {
                            "type": "string",
                            "format": "email",
                            "description": "Customer's email address"
                        },
                        "notes": {
                            "type": "string",
                            "description": "Additional notes about the customer"
                        }
                    },
                    "required": ["customer_id"]
                }
            }
        ]

        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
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
            add_call_conversation(call_sid=call_sid, role="assistant", content=None, function_call={ "name": function_name, "arguments": json.dumps(function_args)})

            add_call_conversation(call_sid=call_sid, role="function", content=function_response, function_name=function_name)

            conversation_history = get_call_conversation(call_sid=call_sid)
            # Get a new response with the function's output
            second_response = openai_client.chat.completions.create(
                model="gpt-4o-mini",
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