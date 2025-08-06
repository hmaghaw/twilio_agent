import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict

import pytz
import requests
from dotenv import load_dotenv
from .performance_utils import log_execution_time

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Constants
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000/api')

HEADERS = {
    "Content-Type": "application/json"
    #,"Authorization": ""  # Will be set by set_auth_token
}

@log_execution_time
class BusinessAdminPrompt:
    def __init__(self, call_meta, base_url=None):
        self.call_meta = call_meta
        self.base_url = base_url or API_BASE_URL
        self.timezone = pytz.timezone('US/Eastern')

    def get_today_and_time(self):
        now = datetime.now(self.timezone)
        output = now.strftime("Today is %A, %B %d, %Y, and the current time is %I:%M %p (Eastern Time).")

        # Remove leading zero from hour if present (e.g. '09' -> '9')
        if output[output.index('current time is ') + 16] == '0':
            output = output[:output.index('current time is ') + 16] + output[output.index('current time is ') + 17:]
        return output
    def prompt_intro(self):
        return f"""You are a friendly phone Information Technology assistant for {self.call_meta['business']['business_name']}. Greet callers warmly.  
Answer the manager’s questions clearly and briefly about appointments or IT complaints.  \n"""

    def current_date_and_time(self):
        today = self.get_today_and_time()
        return f"""CURRENT DATE & TIME:
{today} Use this information to provide time-aware responses, such as suggesting availability later today or referencing specific days (e.g., "tomorrow," "Friday afternoon").\n"""

    @log_execution_time
    def prepare_system_prompt(self):
        """
        Prepare the system prompt for the business admin assistant.
        This will be implemented with specific business admin context and instructions.
        """
        result = self.prompt_intro()
        result += self.current_date_and_time()
        return result



    def dispatch_function_call(self, func_call):
        """
        Dispatch function calls to the appropriate method based on the function name.
        
        Args:
            func_call: The function call object containing name and arguments
            
        Returns:
            The result of the function call
        """
        pass
            
