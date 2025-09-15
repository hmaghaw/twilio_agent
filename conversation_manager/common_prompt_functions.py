import requests
from typing import Callable, Dict, Any

class CommonPromptFunctions:
    """
    A class containing common prompt-related functions that can be used across different prompt classes.
    This helps in reducing code duplication and centralizing common functionality.
    """

    def __init__(self, base_url: str, headers: Dict[str, str], get_translation: Callable[[str], str], call_meta: Dict[str, Any]):
        """
        Initialize the CommonPromptFunctions class.

        Args:
            base_url: The base URL for API requests
            headers: Dictionary of HTTP headers to be used for requests
            get_translation: Function to translate text to the appropriate language
            call_meta: Dictionary containing call metadata including business and customer information
        """
        self.base_url = base_url
        self.headers = headers
        self.get_translation = get_translation
        self.call_meta = call_meta
        self.timezone = 'US/Eastern'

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
