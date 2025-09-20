import requests
import json
import os
import logging

from typing import Callable, Dict, Any, List
from . import utils
# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
class CommonPromptFunctions:
    """
    A class containing common prompt-related functions that can be used across different prompt classes.
    This helps in reducing code duplication and centralizing common functionality.
    """

    def __init__(self, base_url: str, headers: Dict[str, str], call_meta: Dict[str, Any],
                 enriched_functions: List[Dict] = None):
        """
        Initialize the CommonPromptFunctions class.

        Args:
            base_url: The base URL for API requests
            headers: Dictionary of HTTP headers to be used for requests
            call_meta: Dictionary containing call metadata including business and customer information
            enriched_functions: List of function definitions with their metadata
        """
        self.base_url = base_url
        auth_token = utils.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"

        #self.headers = headers
        self.call_meta = call_meta
        self.timezone = 'US/Eastern'
        self.enriched_functions = enriched_functions or []
        self._translations = None
        self.language = self.call_meta['voice']['language']

    def get_all_translations(self) -> Dict[str, Any]:
        """
        Fetch all translations from the translations API endpoint.
        Caches the result to avoid repeated API calls.

        Returns:
            Dict[str, Any]: A dictionary containing all translations
            
        Raises:
            Exception: If there's an error fetching translations or with authentication
        """
        if self._translations is not None:
            return self._translations
            
        try:
            # Generate fresh token for this request
            auth_token = utils.generate_jwt_token()
            if not auth_token:
                raise Exception("Failed to generate authentication token")
                
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {auth_token}"
            }
            
            url = f"{self.base_url}/api/translations/all"
            logger.info(f"Fetching translations from {url}")
            
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()  # This will raise HTTPError for bad responses
            
            self._translations = response.json()
            logger.debug("Successfully fetched translations")
            return self._translations
            
        except requests.exceptions.HTTPError as http_err:
            error_msg = f"HTTP error while fetching translations: {http_err}"
            if response.status_code == 401:
                error_msg = "Authentication failed. Please check your API credentials."
            logger.error(f"{error_msg}. Response: {response.text}")
            raise Exception(error_msg)
            
        except requests.exceptions.RequestException as req_err:
            error_msg = f"Request error while fetching translations: {req_err}"
            logger.error(error_msg)
            raise Exception(error_msg)
            
        except Exception as e:
            error_msg = f"Unexpected error while fetching translations: {str(e)}"
            logger.error(error_msg)
            raise Exception(error_msg)

    def get_translation(self, phrase: str) -> str:
        """
        Get translation for a given phrase in the current language.
        
        Args:
            phrase: The phrase to translate
            
        Returns:
            str: The translated phrase or the original phrase if no translation found
        """
        if not hasattr(self, 'language'):
            self.language = self.call_meta['voice']['language']
            
        translations = self.get_all_translations()
        if phrase in translations:
            return translations[phrase].get(self.language, phrase)
        return phrase

    def current_date_and_time(self) -> str:
        """
        Get the current date and time in a formatted string.

        Returns:
            str: Formatted string with current date and time information
        """
        from . import utils
        today = utils.get_today_and_time(
            timezone_str=self.timezone,
            get_translation=self.get_translation
        )
        title = self.get_translation("CURRENT DATE & TIME")
        result = f"# {title}\n"
        result += f"## {today}\n"
        result += self.get_translation("timezone") + " " + self.call_meta['business']['timezone']
        return result

    def business_information(self) -> str:
        """
        Get formatted business information.

        Returns:
            str: Formatted string with business information
        """
        title = self.get_translation("BUSINESS INFORMATION")
        result = f"# {title}\n"
        result += f"## {self.get_translation('Business Name')}: {self.call_meta['business']['business_name']}\n"
        result += f"## {self.get_translation('Business Phone')}: {self.call_meta['business']['business_phone']}\n"
        return result

    def get_business_working_hours(self) -> str:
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

        for working_hour in working_hours.get('data', []):
            day_of_week = self.get_translation(working_hour['day_of_week'])
            if working_hour['is_closed']:
                result = result + f"{day_of_week}: {self.get_translation('Closed')}\n"
            else:
                from . import utils
                open_time = utils.convert_24_to_12(working_hour['open_time'], get_translation=self.get_translation)
                close_time = utils.convert_24_to_12(working_hour['close_time'], get_translation=self.get_translation)
                result = result + f"{day_of_week}: {open_time} – {close_time}\n"
        return result

    def business_working_hours(self) -> str:
        """
        Get formatted business working hours with a title.

        Returns:
            str: Formatted string with business working hours
        """
        title = self.get_translation("BUSINESS WORKING HOURS")
        result = f"# {title}\n"
        result += self.get_business_working_hours()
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
