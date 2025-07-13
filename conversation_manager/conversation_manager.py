import json
import logging
import os
import random
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Union, reveal_type

import httpx
import openai
from dotenv import load_dotenv
from openai import OpenAI
import requests
import pytz

# Import the CallMeta class from the twilio_voice package
from twilio_voice.call_meta import CallMeta

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Constants
DEFAULT_MODEL_NAME = "gpt-4o-mini"
DEFAULT_MAX_TOKENS = 150
DEFAULT_TEMPERATURE = 0.7
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_BASE_URL = "http://127.0.0.1:5000/api"
HEADERS = {
    "Content-Type": "application/json"
    #,"Authorization": ""  # Will be set by set_auth_token
}


class ConversationManager(CallMeta):
    def __init__(self, call_sid, business_phone, customer_phone):
        # Initialize the CallMeta parent class
        super().__init__(base_url=os.getenv('API_BASE_URL', DEFAULT_BASE_URL))
        
        self.call_sid = call_sid
        self.business_phone = business_phone
        self.customer_phone = customer_phone
        
        # Set auth token if available
        auth_token = os.getenv('AUTH_TOKEN')
        if auth_token:
            self.set_auth_token(auth_token)
            
        self.api_key = os.getenv('OPENAI_API_KEY')
        if not self.api_key:
            raise ValueError("OpenAI API key is required. Set OPENAI_API_KEY environment variable.")

        self.model_name = os.getenv('OPENAI_MODEL', DEFAULT_MODEL_NAME)
        self.max_tokens = int(os.getenv('OPENAI_MAX_TOKENS', DEFAULT_MAX_TOKENS))
        self.temperature = float(os.getenv('OPENAI_TEMPERATURE', DEFAULT_TEMPERATURE))
        self.max_retries = int(os.getenv('OPENAI_MAX_RETRIES', DEFAULT_MAX_RETRIES))
        self.timeout_seconds = int(os.getenv('OPENAI_TIMEOUT_SECONDS', DEFAULT_TIMEOUT_SECONDS))

        # Initialize OpenAI client with custom HTTP client for better timeout handling
        self.client = OpenAI(
            api_key=self.api_key,
            http_client=httpx.Client(
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
            )
        )
        self.functions = self.load_functions()
        
        # Get or create call metadata
        self.call_meta = self.get_call_meta(
            call_sid=self.call_sid,
            business_phone=self.business_phone,
            customer_phone=self.customer_phone
        )
        
        self.call_messages = self.initiate_system_prompt()


    def load_functions(self) -> list:
        """Load function definitions from JSON configuration file."""
        try:
            config_path = os.path.join(os.path.dirname(__file__), 'config', 'functions.json')
            with open(config_path, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning("Functions configuration file not found. Function calling will be disabled.")
            return []
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in functions configuration: {e}")
            return []

    # get_call_meta is now inherited from CallMeta class

    def get_today_and_time(self):
        # Define Eastern Time zone
        eastern = pytz.timezone('US/Eastern')
        now = datetime.now(eastern)

        output = now.strftime("Today is %A, %B %d, %Y, and the current time is %I:%M %p (Eastern Time).")

        # Remove leading zero from hour if present (e.g. '09' -> '9')
        if output[output.index('current time is ') + 16] == '0':
            output = output[:output.index('current time is ') + 16] + output[output.index('current time is ') + 17:]

        return output
        # Format the string

    def convert_24_to_12(self, time_24):
        # Parse 24-hour time with seconds
        t = datetime.strptime(time_24, "%H:%M:%S")
        # Format to 12-hour time without seconds, with AM/PM
        formatted = t.strftime("%I:%M %p")  # Use %-I on Linux/macOS, %I on Windows

        # Remove leading zero from hour on Windows
        if formatted.startswith('0'):
            formatted = formatted[1:]
        return formatted

    def get_business_working_hours(self):
        result = ""
        url = f"{DEFAULT_BASE_URL}/business/working-hours"
        payload = {
            "business_id": self.call_meta['business']['business_id']
        }
        response = requests.post(url, json=payload, headers=HEADERS)
        working_hours = response.json()
        for working_hour in working_hours['working_hours']:
            if working_hour['is_closed']:
                result = result + f"{working_hour['day_of_week']}: Closed\n"
            else:
                open_time = self.convert_24_to_12(working_hour['open_time'])
                close_time = self.convert_24_to_12(working_hour['close_time'])
                result = result + f"{working_hour['day_of_week']}: {open_time} – {close_time}\n"

        return result

    def prompt_intro(self, call_meta):
        result = f"""You are a friendly phone assistant for {call_meta['business']['business_name']}. Greet callers warmly. 
                Answer questions clearly and briefly. Offer the service name, price, and duration only when asked. 
                Help with bookings by asking what service and time they prefer. \n"""
        return result

    def current_date_and_time(self):
        today = self.get_today_and_time()
        result = f"CURRENT DATE & TIME:\n"
        result = result + f"""{today} Use this information to provide time-aware responses, such as suggesting availability later today or referencing specific days (e.g., “tomorrow,” “Friday afternoon”).\n"""
        return result

    def greet_customer(self, call_meta):
        result = "CUSTOMER INFORMATION:\n"
        result += f"customer_id: {call_meta['customer']['customer_id']}\n"

        if call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\n"
            result += "Only ask for the customer’s name if they are making a booking.\n"
            result += "When the name is provided, call the `update_customer` function as defined in the FUNCTION INSTRUCTIONS.\n"
        else:
            result += (
                f"When greeting, say: Hi {call_meta['customer']['first_name']}, "
                "thanks for calling Luxe Hair Studio! How can I help you today?\n"
            )

        return result

    def business_information(self, call_meta):
        result = "BUSINESS INFORMATION:\n"
        result = result + f"Business Name: {call_meta['business']['business_name']}\n"
        result = result + f"Business Phone: {call_meta['business']['business_phone']}\n"
        return result

    def business_working_hours(self):
        result = f"BUSINESS WORKING HOURS:\n"
        result = result + self.get_business_working_hours()
        return result

    def services(self, call_meta):
        result = "SERVICES: \n"
        for service in call_meta['services']:
            result = result + f"{service['name']} – ${service['price']} – {service['duration_minutes']} mins – {service['description']} - service_id: {service['service_id']}\n"

        return result

    def examples_of_concise_responses(self, call_meta):
        result = "EXAMPLES OF CONCISE RESPONSES: \n"
        for service in call_meta['services']:
            result = result + f"- A {service['name']} is ${service['price']}, takes {service['duration_minutes']} minutes. It includes a {service['description']}. \n"

        result = result + f"- When would you like to come in?\n"
        if call_meta['customer']['first_name'] == 'Guest':
            result = result + f"- If booking: “Great! May I have your name, please?”\n"
        else:
            pass

        result = result + f"- We’re open until 7 PM today. Would you like something this afternoon?\n"
        result = result + f"- You can also reach us at {call_meta['business']['business_phone']} if needed.\n"
        result = result + f"Keep replies short, polite, and helpful.\n"
        return result

    def functions_calling_instructions(self, call_meta):
        result = "FUNCTION INSTRUCTIONS\n"
        result += "Always confirm with the customer before performing any appointment-related action (booking, rescheduling, or canceling).\n"
        result += "Only proceed if the customer explicitly agrees after you confirm the details.\n"
        result += "The only exception is `update_customer`, which should be called immediately after the customer provides their name.\n\n"

        result += "1. Booking an Appointment\n"
        result += "If the customer wants to book a service, ask for the desired service, date, and time. Then call the function:\n\n"
        result += "book_appointment(date, time, service_id)\n"
        result += "Parameters:\n\n"
        result += "date: Appointment date in \"YYYY-MM-DD\" format\n\n"
        result += "time: Appointment time in \"HH:MM\" 24-hour format\n\n"
        result += "service_id: The ID of the selected service (e.g., 2 for Men’s Haircut)\n\n"
        result += "Example Call:\n"
        result += "book_appointment({\"date\": \"2025-07-11\", \"time\": \"14:30\", \"service_id\": 2 })\n\n"

        result += "2. Updating an Appointment\n"
        result += "If the customer wants to change the date and/or time of an existing appointment (without changing the service), ask for the new date and time. Then call the function:\n\n"
        result += "update_appointment(appointment_id, date, time)\n"
        result += "Parameters:\n\n"
        result += "appointment_id: ID of the appointment to update\n"
        result += "date: New date in \"YYYY-MM-DD\" format\n"
        result += "time: New time in \"HH:MM\" 24-hour format\n\n"
        result += "Example Call:\n"
        result += "update_appointment({\"appointment_id\": 101, \"date\": \"2025-07-20\", \"time\": \"14:00\" })\n\n"

        result += "3. Cancelling an Appointment\n"
        result += "If the customer asks to cancel an existing appointment, confirm the correct appointment_id, then call:\n\n"
        result += "cancel_appointment(appointment_id)\n"
        result += "Parameters:\n\n"
        result += "appointment_id: ID of the appointment to cancel\n\n"
        result += "Example Call:\n"
        result += "cancel_appointment({ \"appointment_id\": 101})\n"

        result += "4. Updating Customer Information\n"
        result += "If the customer provides their name during booking and it is not already known, call:\n\n"
        result += "update_customer(customer_id, first_name, last_name)\n"
        result += "Parameters:\n\n"
        result += "customer_id: ID of the customer (e.g., 8)\n"
        result += "first_name: Customer’s first name\n"
        result += "last_name: Customer’s last name\n\n"
        result += "Example Call:\n"
        result += "update_customer({ \"customer_id\": 8, \"first_name\": \"Hany\", \"last_name\": \"Elgaml\" })\n"

        return result

    def appointments_for_customer(self, call_meta):
        result = "APPOINTMENTS FOR CUSTOMER: \n"
        no_appointments = True
        for appointment in call_meta['customer']['appointments']  :
            result = result + f"– {appointment['service_name']} – {appointment['start_time']} - appointment_id: {appointment['appointment_id']} \n"
            no_appointments = False
        if no_appointments:
            result += "The Customer Does NOT have any appointments\n"
        return result

    def prepare_system_prompt(self):
        call_meta = self.call_meta
        result = self.prompt_intro(call_meta)
        result = result + self.current_date_and_time()
        result = result + self.greet_customer(call_meta)
        result = result + self.business_information(call_meta)
        result = result + self.business_working_hours()
        result = result + self.appointments_for_customer(call_meta)
        result = result + self.services(call_meta)
        result = result + self.functions_calling_instructions(call_meta)
        result = result + self.examples_of_concise_responses(call_meta)

        return result

    def initiate_system_prompt(self) :
        # If there is no call conversation history. Add the system prompt to the history
        messages = self.get_call_conversation()
        if len(messages) == 0:
            try:
                system_prompt = self.prepare_system_prompt()
                self.add_call_conversation(call_sid=self.call_sid, role="system", content=system_prompt)
                return True
            except FileNotFoundError:
                logger.error("System prompt file not found. Using default prompt.")
                default_prompt = "You are a helpful assistant."
                self.add_call_conversation(call_sid=self.call_sid, role="system", content=default_prompt)
            except Exception as e:
                logger.error(f"Error initializing system prompt: {str(e)}")
                raise

        else:
            return self.get_call_conversation()

    def add_call_conversation(self, call_sid: str, role: str, content: str,
                           function_name: Optional[str] = None,
                           function_payload: Optional[Dict] = None) -> Dict:
        """
        Add a message to the conversation history for a specific call SID.

        Args:
            call_sid: The unique identifier for the call
            role: The role of the message sender (e.g., 'system', 'user', 'assistant')
            content: The content of the message
            function_name: Optional name of the function being called
            function_call: Optional function call details

        Returns:
            Dict containing the status of the operation or error message
        """
        url = f"{self.base_url}/call-conversation/add"
        if function_name is None:
            payload = {
                "call_sid": call_sid,
                "role": role,
                "content": content
            }
        else:
            if role == "assistant":
                payload = {
                    "call_sid": call_sid,
                    "role": role,
                    "content": None,
                    "function_call": {
                        "name": function_name,
                        "arguments": function_payload
                    }
                }
            elif role == "function":
                 payload = {
                    "call_sid": call_sid,
                    "role": role,
                    "name": function_name,
                    "content": content
                }
        try:
            response = httpx.post(url, json=payload, headers=self.headers, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error adding to conversation history: {str(e)}")
            return {"status": "error", "message": f"Failed to add to conversation history: {str(e)}"}

    def get_call_conversation(self):
        """
        Retrieve and format the conversation history for a specific call.

        Args:
            call_sid: The unique identifier for the call

        Returns:
            List of dictionaries containing formatted conversation history with keys:
            - role: The role of the message sender
            - content: The message content
            - name: Optional function name (for function calls)
            - function_call: Optional function call details
        """
        url = f"{DEFAULT_BASE_URL}/call-conversation/list"
        payload = {
            "call_sid": self.call_sid
        }
        response = requests.post(url, json=payload, headers=HEADERS)
        conversation = response.json()

        if 'error' in conversation:
            return []

        formatted_history = []
        for message in conversation['items']:
            formatted_message = {
                'role': message.get('role'),
                'content': message.get('content', '')
            }

            if message['name'] is not None:
                formatted_message['name'] = message['name']

            if message['function_call'] is not None:
                formatted_message['function_call'] = message['function_call']

            formatted_history.append(formatted_message)

        return formatted_history

    async def get_ai_reponse(self):
        self.call_messages = self.get_call_conversation()
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=self.call_messages,
            functions=self.functions,
            function_call="auto",
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            timeout=self.timeout_seconds
        )
        result =  response.choices[0].message.content


        # Check if function was called
        if response.choices[0].finish_reason == "function_call":
            func_call = response.choices[0].message.function_call
            self.add_call_conversation(call_sid=self.call_sid, role="assistant",
                                       content=result, function_name=func_call.name,
                                       function_payload=func_call.arguments)
            args = json.loads(func_call.arguments)
            if func_call.name == "book_appointment":
                result = self.book_appointment(**args)
            elif func_call.name == "update_appointment":
                result = self.update_appointment(**args)
            elif func_call.name == "cancel_appointment":
                result = self.cancel_appointment(**args)
            elif func_call.name == "update_customer":
                result = self.update_customer(**args)
            response = await self.get_ai_reponse()
            print(response)
        else:
            self.add_call_conversation(call_sid=self.call_sid, role="assistant", content=result)
        return result

    def process_user_input(self, user_input):
        self.add_call_conversation(call_sid=self.call_sid, role="user", content=user_input)
        response = self.get_ai_reponse()
        return response

    def book_appointment(self, date: str, time: str, service_id: int):
        customer_id = self.call_meta['customer']['customer_id']
        business_id = self.call_meta['business']['business_id']
        start_time = f"{date}T{time}"
        url = f"{DEFAULT_BASE_URL}/appointments"
        payload = {
          "business_id": business_id,
          "customer_id": customer_id,
          "service_id": service_id,
          "start_time": start_time
        }
        response = requests.post(url, json=payload, headers=HEADERS)
        res = response.json()
        # You can write logic here to actually book into your DB or system
        if 'status' in res:
            if res['status'] == 'scheduled':
                result = "Appointment booked successfully"
        elif 'error' in res:
            result = res["error"]

        self.add_call_conversation(call_sid=self.call_sid, role="function", function_name="book_appointment", content=result)
        return result

    def update_appointment(self, appointment_id: int, date: str, time: str):
        url = f"{DEFAULT_BASE_URL}/appointments"
        payload = {
          "appointment_id": appointment_id,
          "date": date,
          "time": time
        }
        response = requests.put(url, json=payload, headers=HEADERS)
        res = response.json()
        # You can write logic here to actually book into your DB or system
        if 'success' in res:
            result = res['message']
        else:
            result = "There was an error updating the appointment"

        self.add_call_conversation(call_sid=self.call_sid, role="function", function_name="update_appointment", content=result)
        return result

    def cancel_appointment(self, appointment_id: int):
        url = f"{DEFAULT_BASE_URL}/appointments"
        payload = {
          "appointment_id": appointment_id
        }
        response = requests.delete(url, json=payload, headers=HEADERS)
        res = response.json()
        # You can write logic here to actually book into your DB or system
        if 'success' in res:
            result = res['message']
        else:
            result = "There was an error deleting the appointment"

        self.add_call_conversation(call_sid=self.call_sid, role="function", function_name="cancel_appointment", content=result)
        return result

    def update_customer(self, customer_id: int, first_name: str, last_name: str):
        url = f"{DEFAULT_BASE_URL}/customers"
        payload = {
          "customer_id": customer_id,
          "first_name": first_name,
          "last_name": last_name
        }
        response = requests.put(url, json=payload, headers=HEADERS)
        res = response.json()
        # You can write logic here to actually book into your DB or system
        if 'success' in res:
            result = res['message']
        else:
            result = "There was an error updating the customer"

        self.add_call_conversation(call_sid=self.call_sid, role="function", function_name="update_customer", content=result)
        return result


# In this class the way it works is that the main function used is process_user_input. It takes the user_input and calls get_ai_reponse then retuens the result.
# This result can be used by Voice or by Text Chat.
# The history of each call is saved in a database table including the system prompt. and each time get_ai_reponse, the history of the call is retrived by calling
# get_call_conversation which calls the API /call-conversation/list with call_sid in the payload.
# The ConversationManager is initialized with the call_sid. and the call_messages is retrieved upon
# class Initialization of ConversationManager


# call_sid = "Friday-2025-07-11"
# business_phone ="+16473605789"
# customer_phone ="+16476248506"
# conversation = ConversationManager(call_sid, business_phone, customer_phone)
# conversation.prepare_system_prompt()


# messages = conversation.get_call_conversation(call_sid)
# responses = conversation.get_ai_reponse(messages)
#
# call_sid = "cli-session-002"
# conversation = ConversationManager(call_sid)
#
# pass