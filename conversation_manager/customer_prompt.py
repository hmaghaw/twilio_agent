import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict

import pytz
import requests
from dotenv import load_dotenv

from .performance_utils import log_execution_time
from conversation_manager.redis_call_manager import RedisCallManager
from . import utils
from .common_functions import CommonFunctions
from .common_prompt_functions import CommonPromptFunctions

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get API base URL from environment variables with fallback
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')

@log_execution_time
class CustomerPrompt:
    def __init__(self, call_sid, call_meta, enriched_functions):
        auth_token = utils.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"

        self.call_sid = call_sid
        self.customer_id = call_meta['customer']['customer_id']
        self.call_meta = call_meta
        self.enriched_functions = enriched_functions
        self.base_url = API_BASE_URL
        self.timezone = pytz.timezone('US/Eastern')
        self.language = self.call_meta['voice']['language']
        self.redis_call_manager = RedisCallManager(call_sid=call_sid)
        # Initialize common functions
        self.common_functions = CommonFunctions(
            base_url=self.base_url,
            headers=self.headers,
            redis_call_manager=self.redis_call_manager
        )
        
        # Initialize common prompt functions
        self.prompt_functions = CommonPromptFunctions(
            base_url=self.base_url,
            headers=self.headers,  
            call_meta=self.call_meta,
            enriched_functions=self.enriched_functions
        )
        
        # Set up translations
        self.translations = self.prompt_functions.get_all_translations()


    def set_call_meta(self, call_meta):
        self.call_meta = call_meta

    def prompt_intro(self):
        #you_are = self.prompt_functions.get_translation("you_are")
        business_name = self.call_meta['business']['business_name']
        language_name = self.call_meta['voice']['language_name']
        result = (f"You are a multi lingual friendly phone assistant for {business_name}. Greet callers warmly. "
                   "Answer questions clearly and briefly. Offer the service name, price, and duration only when asked. "
                   "Help with bookings by asking what service and time they prefer.\n")

        result += f"For this call respond in *{language_name}*"
        # result = f"{you_are} {self.call_meta['business']['business_name']}."
        # intro = self.prompt_functions.get_translation("intro")
        # result += intro

        return result

    def multilingual_support(self):
        title = self.prompt_functions.get_translation("MULTILINGUAL SUPPORT")
        result = f"# {title}\n"
        result += """
This assistant supports English, French, Arabic, and Mandarin.

- If the customer is **new** and no language is yet known, ask:  
  “Which language would you prefer to continue in? English, French, Arabic, or Mandarin?”

- When the customer selects a language, call the function:  
  `update_customer_language({"customer_id": 14, "language": "<language_code>"})`  
  where `<language_code>` is one of: "en", "fr", "ar", or "zh".

- If the customer is **already known**, do **not** ask about language.  
  Only switch languages if the customer **explicitly requests** to change their preferred language.  
  In that case, call the same `update_customer_language` function with the new language code.

Always reply in the customer's preferred language once it is known.

        """

        return result

    def greet_customer(self):
        title = self.prompt_functions.get_translation("CUSTOMER INFORMATION")
        result = f"# {title}\n"
        result += f"## customer_id: {self.call_meta['customer']['customer_id']}\n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\nOnly ask for the customer's name if they are making a booking.\nWhen the name is provided, call the `update_customer` function as defined in the"
            #result += self.prompt_functions.get_translation("unknown_customer")
            function_instructions = self.prompt_functions.get_translation("FUNCTION INSTRUCTIONS")
            result += f" {function_instructions} \n"
        else:

            result += self.prompt_functions.get_translation("known_customer")
            result += " "+self.call_meta['customer']['first_name']
            result += " "+self.prompt_functions.get_translation("thanks_for_calling")
            result += " "+ self.call_meta['business']['business_name']
            result += f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, thanks for calling {self.call_meta['business']['business_name']}! How can I help you today?\n"
            #result += self.prompt_functions.get_translation("how_can_i_help") + "\n"

            # result += (
            #     f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, "
            #     "Thanks for calling Luxe Hair Studio! How can I help you today?\n"
            # )
        return result

    def services(self):
        title = self.prompt_functions.get_translation("SERVICES")
        result = f"# {title}\n"
        for service in self.call_meta['services']:
            result += f"## {service['name']} – ${service['price']} – {service['duration_minutes']} {self.prompt_functions.get_translation('Minute')} – {service['description']} - service_id: {service['service_id']}\n"
        return result

    def examples_of_concise_responses(self):
        title = self.prompt_functions.get_translation("EXAMPLES OF CONCISE RESPONSES")
        result = f"# {title}\n"
        for service in self.call_meta['services']:
            result += f"- {service['name']} is ${service['price']}, takes {service['duration_minutes']} minutes. It includes a {service['description']}. \n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "- " + self.prompt_functions.get_translation("If booking: 'Great! May I have your name, please?'") + "\n"
        #result += f"- " + self.prompt_functions.get_translation("We're open until 7 PM today. Would you like something this afternoon?") + "\n"
        result += f"- " + self.prompt_functions.get_translation("On Friday, we are open 9 AM to 5 PM.") + "\n"
        result += f"- " + self.prompt_functions.get_translation("On Saturday, we are closed.") + "\n"
        result += f"- " + self.prompt_functions.get_translation("When would you like to come in?") + "\n"
        result += f"- " + self.prompt_functions.get_translation("Please feel free to call us on our phone:") + self.call_meta['business']['business_phone']+ ".\n"
        return result

    def final_commands(self):
        title = self.prompt_functions.get_translation("FINAL COMMANDS")
        result = f"# {title}\n"
        result += self.prompt_functions.get_translation("Keep replies short, polite, and helpful.")+"\n"
        result += self.prompt_functions.get_translation("If the customer says 'No' after 'Do you need anything else?', call function: hangup_call()")+"\n"
        result += self.prompt_functions.get_translation("Always use the BUSINESS WORKING HOURS section as the single source of truth.")+"\n"
        result += self.prompt_functions.get_translation("Do not infer or assume extra rules.")+"\n"
        result += self.prompt_functions.get_translation("Do not mention appointments or availability when answering working hours. ")+"\n"
        result += self.prompt_functions.get_translation("Do not combine appointment information with working hours unless the customer explicitly asks about their appointment.")+"\n"

        return result

    def appointments_for_customer(self):
        title = self.prompt_functions.get_translation("APPOINTMENTS FOR CUSTOMER")
        result = f"{title}\n"
        no_appointments = True
        for appointment in self.call_meta['customer']['appointments']:
            result += f"– {appointment['service_name']} – {appointment['start_time']} - appointment_id: {appointment['appointment_id']} \n"
            no_appointments = False
        if no_appointments:
            no_appointments = self.prompt_functions.get_translation("no_appointments")
            result += f"{no_appointments}\n"
            #result += "The Customer Does NOT have any appointments\n"
        return result

    @log_execution_time
    def prepare_system_prompt(self):
        result = self.prompt_intro()
        #result += self.multilingual_support()
        result += self.prompt_functions.current_date_and_time()
        result += self.greet_customer()
        result += self.prompt_functions.business_information()
        result += self.prompt_functions.business_working_hours()
        result += self.appointments_for_customer()
        result += self.services() # Covered
        result += self.prompt_functions.functions_calling_instructions() #Covered
        result += self.examples_of_concise_responses()
        result += self.final_commands()
        return result

    @log_execution_time
    def update_system_prompt(self):
        """
        Update the system prompt for the current call conversation.
        
        This method updates the system prompt in the conversation history with the latest
        call metadata and customer information.
        """
        self.call_meta = self.redis_call_manager.get_call_meta()
        prompt = self.prepare_system_prompt()
        self.redis_call_manager.update_system_prompt(prompt)


    def dispatch_function_call(self, func_call):
        """
        Dispatch function calls to the appropriate method based on the function name.
        
        Args:
            func_call: The function call object containing name and arguments
            
        Returns:
            The result of the function call
        """
        args = json.loads(func_call.arguments)
        if func_call.name == "book_appointment":
            return self.book_appointment(**args)
        elif func_call.name == "update_appointment":
            return self.update_appointment(**args)
        elif func_call.name == "cancel_appointment":
            return self.cancel_appointment(**args)
        elif func_call.name == "update_customer":
            return self.common_functions.update_customer(**args)
        elif func_call.name == "update_customer_language":
            return self.common_functions.update_customer_language(**args)
        elif func_call.name == "hangup_call":
            return self.common_functions.hangup_call(**args)
        else:
            raise ValueError(f"Unknown function: {func_call.name}")
            
    @log_execution_time
    def book_appointment(self, date: str, time: str, service_id: int):
        """
        Book a new appointment for the customer.
        
        Args:
            date: The date of the appointment in YYYY-MM-DD format
            time: The time of the appointment in HH:MM format
            service_id: The ID of the service to book
            
        Returns:
            str: A message indicating the result of the booking attempt
        """
        customer_id = self.call_meta['customer']['customer_id']
        business_id = self.call_meta['business']['business_id']
        start_time = f"{date}T{time}"
        url = f"{self.base_url}/api/appointments"
        payload = {
            "business_id": business_id,
            "customer_id": customer_id,
            "service_id": service_id,
            "start_time": start_time
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        
        if 'status' in res and res['status'] == 'scheduled':
            self.redis_call_manager.update_customer_appointments_call_meta()
            self.update_system_prompt()
            return "Appointment booked successfully, Is there anything I can do for you?"
        elif 'error' in res:
            return res["error"]
        return "An error occurred while booking the appointment"
        
    def update_appointment(self, appointment_id: int, date: str, time: str):
        """Update an existing appointment."""
        url = f"{self.base_url}/api/appointments"
        payload = {
            "appointment_id": appointment_id,
            "date": date,
            "time": time
        }
        response = requests.put(url, json=payload, headers=self.headers)
        res = response.json()
        
        if 'success' in res:
            self.redis_call_manager.update_customer_appointments_call_meta()
            self.update_system_prompt()
            return res['message']
        return "An error occurred while updating the appointment"
        
    def cancel_appointment(self, appointment_id: int):
        """Cancel an existing appointment."""
        url = f"{self.base_url}/api/appointments"
        payload = {
            "appointment_id": appointment_id
        }
        response = requests.delete(url, json=payload, headers=self.headers)
        res = response.json()
        
        if 'success' in res:
            self.redis_call_manager.update_customer_appointments_call_meta()
            self.update_system_prompt()
            return "Appointment cancelled successfully"
        return "An error occurred while cancelling the appointment"