import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict

import pytz
import requests
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Constants
DEFAULT_BASE_URL = "http://127.0.0.1:5000/api"


class CustomerPrompt:
    def __init__(self, call_meta, base_url=None):
        self.call_meta = call_meta
        self.base_url = base_url or os.getenv('API_BASE_URL', DEFAULT_BASE_URL)
        self.timezone = pytz.timezone('US/Eastern')

    def get_today_and_time(self):
        now = datetime.now(self.timezone)
        output = now.strftime("Today is %A, %B %d, %Y, and the current time is %I:%M %p (Eastern Time).")

        # Remove leading zero from hour if present (e.g. '09' -> '9')
        if output[output.index('current time is ') + 16] == '0':
            output = output[:output.index('current time is ') + 16] + output[output.index('current time is ') + 17:]
        return output

    def convert_24_to_12(self, time_24):
        # Parse 24-hour time with seconds
        t = datetime.strptime(time_24, "%H:%M:%S")
        # Format to 12-hour time without seconds, with AM/PM
        formatted = t.strftime("%I:%M %p")

        # Remove leading zero from hour on Windows
        if formatted.startswith('0'):
            formatted = formatted[1:]
        return formatted

    def get_business_working_hours(self):
        result = ""
        url = f"{self.base_url}/business/working-hours"
        payload = {
            "business_id": self.call_meta['business']['business_id']
        }
        response = requests.post(url, json=payload)
        working_hours = response.json()
        for working_hour in working_hours['working_hours']:
            if working_hour['is_closed']:
                result = result + f"{working_hour['day_of_week']}: Closed\n"
            else:
                open_time = self.convert_24_to_12(working_hour['open_time'])
                close_time = self.convert_24_to_12(working_hour['close_time'])
                result = result + f"{working_hour['day_of_week']}: {open_time} – {close_time}\n"
        return result

    def prompt_intro(self):
        return f"""You are a friendly phone assistant for {self.call_meta['business']['business_name']}. Greet callers warmly. 
                Answer questions clearly and briefly. Offer the service name, price, and duration only when asked. 
                Help with bookings by asking what service and time they prefer. \n"""

    def current_date_and_time(self):
        today = self.get_today_and_time()
        return f"""CURRENT DATE & TIME:
{today} Use this information to provide time-aware responses, such as suggesting availability later today or referencing specific days (e.g., "tomorrow," "Friday afternoon").\n"""

    def greet_customer(self):
        result = "CUSTOMER INFORMATION:\n"
        result += f"customer_id: {self.call_meta['customer']['customer_id']}\n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\n"
            result += "Only ask for the customer's name if they are making a booking.\n"
            result += "When the name is provided, call the `update_customer` function as defined in the FUNCTION INSTRUCTIONS.\n"
        else:
            result += (
                f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, "
                "thanks for calling Luxe Hair Studio! How can I help you today?\n"
            )
        return result

    def business_information(self):
        result = "BUSINESS INFORMATION:\n"
        result += f"Business Name: {self.call_meta['business']['business_name']}\n"
        result += f"Business Phone: {self.call_meta['business']['business_phone']}\n"
        return result

    def business_working_hours(self):
        return f"BUSINESS WORKING HOURS:\n{self.get_business_working_hours()}"

    def services(self):
        result = "SERVICES: \n"
        for service in self.call_meta['services']:
            result += f"{service['name']} – ${service['price']} – {service['duration_minutes']} mins – {service['description']} - service_id: {service['service_id']}\n"
        return result

    def examples_of_concise_responses(self):
        result = "EXAMPLES OF CONCISE RESPONSES: \n"
        for service in self.call_meta['services']:
            result += f"- A {service['name']} is ${service['price']}, takes {service['duration_minutes']} minutes. It includes a {service['description']}. \n"
        result += f"- When would you like to come in?\n"
        if self.call_meta['customer']['first_name'] == 'Guest':
            result += f"- If booking: 'Great! May I have your name, please?'\n"
        result += f"- We're open until 7 PM today. Would you like something this afternoon?\n"
        result += f"- You can also reach us at {self.call_meta['business']['business_phone']} if needed.\n"
        result += f"Keep replies short, polite, and helpful.\n"
        return result

    def functions_calling_instructions(self):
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
        result += "service_id: The ID of the selected service (e.g., 2 for Men's Haircut)\n\n"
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
        result += "first_name: Customer's first name\n"
        result += "last_name: Customer's last name\n\n"
        result += "Example Call:\n"
        result += "update_customer({ \"customer_id\": 8, \"first_name\": \"Hany\", \"last_name\": \"Elgaml\" })\n"

        return result

    def appointments_for_customer(self):
        result = "APPOINTMENTS FOR CUSTOMER: \n"
        no_appointments = True
        for appointment in self.call_meta['customer']['appointments']:
            result += f"– {appointment['service_name']} – {appointment['start_time']} - appointment_id: {appointment['appointment_id']} \n"
            no_appointments = False
        if no_appointments:
            result += "The Customer Does NOT have any appointments\n"
        return result

    def prepare_system_prompt(self):
        result = self.prompt_intro()
        result += self.current_date_and_time()
        result += self.greet_customer()
        result += self.business_information()
        result += self.business_working_hours()
        result += self.appointments_for_customer()
        result += self.services()
        result += self.functions_calling_instructions()
        result += self.examples_of_concise_responses()
        return result
        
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
        else:
            raise ValueError(f"Unknown function: {func_call.name}")
            
    def book_appointment(self, date: str, time: str, service_id: int):
        """Book a new appointment."""
        customer_id = self.call_meta['customer']['customer_id']
        business_id = self.call_meta['business']['business_id']
        start_time = f"{date}T{time}"
        url = f"{self.base_url}/appointments"
        payload = {
            "business_id": business_id,
            "customer_id": customer_id,
            "service_id": service_id,
            "start_time": start_time
        }
        response = requests.post(url, json=payload)
        res = response.json()
        
        if 'status' in res and res['status'] == 'scheduled':
            return "Appointment booked successfully"
        elif 'error' in res:
            return res["error"]
        return "An error occurred while booking the appointment"
        
    def update_appointment(self, appointment_id: int, date: str, time: str):
        """Update an existing appointment."""
        url = f"{self.base_url}/appointments"
        payload = {
            "appointment_id": appointment_id,
            "date": date,
            "time": time
        }
        response = requests.put(url, json=payload)
        res = response.json()
        
        if 'success' in res:
            return res['message']
        return "An error occurred while updating the appointment"
        
    def cancel_appointment(self, appointment_id: int):
        """Cancel an existing appointment."""
        url = f"{self.base_url}/appointments"
        payload = {
            "appointment_id": appointment_id
        }
        response = requests.delete(url, json=payload)
        res = response.json()
        
        if 'success' in res:
            return "Appointment cancelled successfully"
        return "An error occurred while cancelling the appointment"
        
    def update_customer(self, customer_id: int, first_name: str, last_name: str):
        """Update customer information."""
        url = f"{self.base_url}/customers"
        payload = {
            "customer_id": customer_id,
            "first_name": first_name,
            "last_name": last_name
        }
        response = requests.put(url, json=payload)
        res = response.json()
        
        if 'success' in res:
            return "Customer information updated successfully"
        return "An error occurred while updating customer information"
