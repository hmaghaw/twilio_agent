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

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get API base URL from environment variables with fallback
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')

@log_execution_time
class CustomerPrompt:
    def __init__(self, call_sid, call_meta, enriched_functions):
        auth_token = self.generate_jwt_token()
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
        #self.call_meta_class = CallMeta(call_sid=call_sid)
        self.translations = self.get_all_translations()
        self.redis_call_manager = RedisCallManager(call_sid=call_sid)

    def generate_jwt_token(self, validity=8640):  # -8640000
        import jwt
        from jwt import ExpiredSignatureError, InvalidTokenError
        import os
        import time
        """Generate JWT token for user"""
        payload = {
            'user_id': 999,
            'email': "hanyelgaml@ideationmax.com",
            'business_id': 999,
            'role': "admin",
            'exp': int(time.time()) + validity,  # expires in 24 hours
            'iat': int(time.time())
        }
        SECRET_KEY = os.getenv('JWT_SECRET_KEY')
        token = jwt.encode(payload, SECRET_KEY, algorithm='HS256')
        return token

    def set_call_meta(self, call_meta):
        self.call_meta = call_meta

    @log_execution_time(log_args=False, log_return=False)
    def get_all_translations(self) :
        """
        Fetch all translations from the translations API endpoint.

        Returns:
            Dict[str, Any]: A dictionary containing all translations
        """
        url = f"{self.base_url}/api/translations/all"
        response = requests.get(url,headers=self.headers)
        response.raise_for_status()  # Raise an exception for bad status codes
        return response.json()

    #@log_execution_time
    def get_translation(self, phrase):
        if phrase in self.translations:
            return self.translations[phrase][self.language]
        else:
            return phrase

    def get_today_and_time(self):
        now = datetime.now(self.timezone)

        day_of_week = self.get_translation(now.strftime('%A'))
        month = self.get_translation(now.strftime('%B'))
        day = now.day
        year = now.year
        hour_12 = int(now.strftime('%I'))  # integer hour without leading zero
        minute = now.strftime('%M')
        am_pm = self.get_translation(now.strftime('%p'))

        output = f"{day_of_week}, {year}-{month}-{day} , {hour_12}:{minute} {am_pm}"
        return output

    def convert_24_to_12(self, time_24):
        # Parse 24-hour time with seconds
        t = datetime.strptime(time_24, "%H:%M")
        # Format to 12-hour time without seconds, with AM/PM
        formatted = t.strftime("%I:%M %p")
        formatted = formatted.replace("AM", self.get_translation("AM"))
        formatted = formatted.replace("PM", self.get_translation("PM"))
        # Remove leading zero from hour on Windows
        if formatted.startswith('0'):
            formatted = formatted[1:]
        return formatted

    @log_execution_time
    def get_business_working_hours(self):
        """
        Retrieve and format the business working hours.
        
        Returns:
            str: Formatted string of working hours for each day of the week
        """
        result = ""
        url = f"{self.base_url}/api/business-hours/get"
        payload = {
            "business_id": self.call_meta['business']['business_id']
        }
        response = requests.post(url, json=payload, headers=self.headers)
        working_hours = response.json()
        for working_hour in working_hours['data']:
            day_of_week = self.get_translation(working_hour['day_of_week'])
            if working_hour['is_closed']:
                result = result + f"{day_of_week}: {self.get_translation('Closed')}\n"
            else:
                open_time = self.convert_24_to_12(working_hour['open_time'])
                close_time = self.convert_24_to_12(working_hour['close_time'])
                result = result + f"{day_of_week}: {open_time} – {close_time}\n"
        return result

    def prompt_intro(self):
        #you_are = self.get_translation("you_are")
        business_name = self.call_meta['business']['business_name']
        language_name = self.call_meta['voice']['language_name']
        result = (f"You are a multi lingual friendly phone assistant for {business_name}. Greet callers warmly. "
                   "Answer questions clearly and briefly. Offer the service name, price, and duration only when asked. "
                   "Help with bookings by asking what service and time they prefer.\n")

        result += f"For this call respond in *{language_name}*"
        # result = f"{you_are} {self.call_meta['business']['business_name']}."
        # intro = self.get_translation("intro")
        # result += intro

        return result

    def multilingual_support(self):
        title = self.get_translation("MULTILINGUAL SUPPORT")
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

    def current_date_and_time(self):
        today = self.get_today_and_time()
        title = self.get_translation("CURRENT DATE & TIME")
        result = f"# {title}\n"
        result += f"## {today}\n"
        #result += self.get_translation("current_date_and_time")+"\n"
        result += self.get_translation("timezone")+ " " + self.call_meta['business']['timezone']
        #result += f"Use this information to provide time-aware responses, such as suggesting availability later today or referencing specific days (e.g., 'tomorrow', 'Friday afternoon').\n"
        return result

    def greet_customer(self):
        title = self.get_translation("CUSTOMER INFORMATION")
        result = f"# {title}\n"
        result += f"## customer_id: {self.call_meta['customer']['customer_id']}\n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\nOnly ask for the customer's name if they are making a booking.\nWhen the name is provided, call the `update_customer` function as defined in the"
            #result += self.get_translation("unknown_customer")
            function_instructions = self.get_translation("FUNCTION INSTRUCTIONS")
            result += f" {function_instructions} \n"
        else:

            result += self.get_translation("known_customer")
            result += " "+self.call_meta['customer']['first_name']
            result += " "+self.get_translation("thanks_for_calling")
            result += " "+ self.call_meta['business']['business_name']
            result += f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, thanks for calling {self.call_meta['business']['business_name']}! How can I help you today?\n"
            #result += self.get_translation("how_can_i_help") + "\n"

            # result += (
            #     f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, "
            #     "Thanks for calling Luxe Hair Studio! How can I help you today?\n"
            # )
        return result

    def business_information(self):
        title = self.get_translation("BUSINESS INFORMATION")
        result = f"# {title}\n"

        result += f"## {self.get_translation('Business Name')}: {self.call_meta['business']['business_name']}\n"
        result += f"## {self.get_translation('Business Phone')}: {self.call_meta['business']['business_phone']}\n"
        return result

    def business_working_hours(self):
        title = self.get_translation("BUSINESS WORKING HOURS")
        result = f"# {title}\n"
        result += self.get_business_working_hours()
        return result

    def services(self):
        title = self.get_translation("SERVICES")
        result = f"# {title}\n"
        for service in self.call_meta['services']:
            result += f"## {service['name']} – ${service['price']} – {service['duration_minutes']} {self.get_translation('Minute')} – {service['description']} - service_id: {service['service_id']}\n"
        return result

    def examples_of_concise_responses(self):
        title = self.get_translation("EXAMPLES OF CONCISE RESPONSES")
        result = f"# {title}\n"
        for service in self.call_meta['services']:
            result += f"- {service['name']} is ${service['price']}, takes {service['duration_minutes']} minutes. It includes a {service['description']}. \n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "- " + self.get_translation("If booking: 'Great! May I have your name, please?'") + "\n"
        #result += f"- " + self.get_translation("We're open until 7 PM today. Would you like something this afternoon?") + "\n"
        result += f"- " + self.get_translation("On Friday, we are open 9 AM to 5 PM.") + "\n"
        result += f"- " + self.get_translation("On Saturday, we are closed.") + "\n"
        result += f"- " + self.get_translation("When would you like to come in?") + "\n"
        result += f"- " + self.get_translation("Please feel free to call us on our phone:") + self.call_meta['business']['business_phone']+ ".\n"
        return result

    def final_commands(self):
        title = self.get_translation("FINAL COMMANDS")
        result = f"# {title}\n"
        result += self.get_translation("Keep replies short, polite, and helpful.")+"\n"
        result += self.get_translation("If the customer says 'No' after 'Do you need anything else?', call function: hangup_call()")+"\n"
        result += self.get_translation("Always use the BUSINESS WORKING HOURS section as the single source of truth.")+"\n"
        result += self.get_translation("Do not infer or assume extra rules.")+"\n"
        result += self.get_translation("Do not mention appointments or availability when answering working hours. ")+"\n"
        result += self.get_translation("Do not combine appointment information with working hours unless the customer explicitly asks about their appointment.")+"\n"

        return result

    def functions_calling_instructions(self):
        title = self.get_translation("FUNCTION INSTRUCTIONS")
        result = f"# {title}\n"
        result += self.get_translation("functions_calling_instructions")+"\n\n"
        #result += "Always confirm with the customer before performing any appointment-related action (booking, rescheduling, or canceling).\nOnly proceed if the customer explicitly agrees after you confirm the details.\nThe only exception is `update_customer`, which should be called immediately after the customer provides their name."

        for idx, func in enumerate(self.enriched_functions, start=1):
            title = func.get("prompt_title", func.get("name", "Untitled Function"))
            description = func.get("prompt_description", "")
            name = func.get("name", "")
            parameters = func.get("parameters", {})
            props = parameters.get("properties", {})
            required = parameters.get("required", [])

            # Compose parameters section text
            param_lines = []
            for p in required:
                p_desc = props.get(p, {}).get("description", "").strip()
                if p_desc:
                    # Capitalize first letter
                    p_desc = p_desc[0].upper() + p_desc[1:]
                param_lines.append(f"{p}: {p_desc}")

            # Compose example call dictionary string with prompt_example_value or fallback generic
            example_dict = {}
            for p in required:
                p_info = props.get(p, {})
                example_val = p_info.get("prompt_example_value")
                if example_val is None:
                    p_type = p_info.get("type", "string")
                    if p_type == "string":
                        example_val = f"example_{p}"
                    elif p_type == "integer":
                        example_val = 123
                    else:
                        example_val = f"example_{p}"
                example_dict[p] = example_val

            # JSON dumps with indent=None to keep compact example call
            example_call_str = json.dumps(example_dict, separators=(',', ': '))

            # Build the section text
            result += f"## {idx}. {title}\n"
            result += f"{description}"
            result += "Then call the function:\n\n"
            result += f"{name}({', '.join(required)})\n"
            result += "Parameters:\n\n"
            for line in param_lines:
                result += line + "\n\n"
            result += "Example Call:\n"
            result += f"{name}({example_call_str})\n\n"

        return result

    def appointments_for_customer(self):
        title = self.get_translation("APPOINTMENTS FOR CUSTOMER")
        result = f"{title}\n"
        no_appointments = True
        for appointment in self.call_meta['customer']['appointments']:
            result += f"– {appointment['service_name']} – {appointment['start_time']} - appointment_id: {appointment['appointment_id']} \n"
            no_appointments = False
        if no_appointments:
            no_appointments = self.get_translation("no_appointments")
            result += f"{no_appointments}\n"
            #result += "The Customer Does NOT have any appointments\n"
        return result

    @log_execution_time
    def prepare_system_prompt(self):
        result = self.prompt_intro()
        #result += self.multilingual_support()
        result += self.current_date_and_time()
        result += self.greet_customer()
        result += self.business_information()
        result += self.business_working_hours()
        result += self.appointments_for_customer()
        result += self.services() # Covered
        result += self.functions_calling_instructions() #Covered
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
            return self.update_customer(**args)
        elif func_call.name == "update_customer_language":
            return self.update_customer_language(**args)
        elif func_call.name == "hangup_call":
            return self.hangup_call(**args)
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
        
    def update_customer(self, customer_id: int, first_name: str, last_name: str):
        """Update customer information."""
        url = f"{self.base_url}/api/customers"
        payload = {
            "customer_id": customer_id,
            "first_name": first_name,
            "last_name": last_name
        }
        response = requests.put(url, json=payload, headers=self.headers)
        res = response.json()
        
        if 'success' in res:
            self.redis_call_manager.update_customer_call_meta(first_name=first_name, last_name=last_name)
            self.update_system_prompt()
            return "Customer information updated successfully"
        return "An error occurred while updating customer information"

    def update_customer_language(self, customer_id: int, language: str):
        """Update customer's preferred language."""
        url = f"{self.base_url}/api/customers"
        payload = {
            "customer_id": customer_id,
            "language": language
        }
        response = requests.put(url, json=payload)
        res = response.json()

        if 'success' in res:
            self.redis_call_manager.update_customer_language_call_meta(language=language)
            self.update_system_prompt()
            return "update_customer_language"
        return "An error occurred while updating customer language"

    def hangup_call(self):
        return "hangup"