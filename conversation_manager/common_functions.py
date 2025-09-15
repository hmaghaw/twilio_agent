import requests
from typing import Optional, Dict, Any
from .redis_call_manager import RedisCallManager

class CommonFunctions:
    """
    A class containing common functions that can be used across different prompt classes.
    This helps in reducing code duplication and centralizing common functionality.
    """

    def __init__(self, base_url: str, headers: Dict[str, str], redis_call_manager: RedisCallManager):
        """
        Initialize the CommonFunctions class.

        Args:
            base_url: The base URL for API requests
            headers: Dictionary of HTTP headers to be used for requests
            redis_call_manager: Instance of RedisCallManager for cache operations
        """
        self.base_url = base_url
        self.headers = headers
        self.redis_call_manager = redis_call_manager

    def update_customer(self, customer_id: int, first_name: str, last_name: str) -> str:
        """
        Update customer information.

        Args:
            customer_id: The ID of the customer to update
            first_name: New first name for the customer
            last_name: New last name for the customer

        Returns:
            str: Success or error message
        """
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
            return "Customer information updated successfully"
        return "An error occurred while updating customer information"

    def update_customer_language(self, customer_id: int, language: str) -> str:
        """
        Update customer's preferred language.

        Args:
            customer_id: The ID of the customer to update
            language: New language code (e.g., 'en', 'fr', 'ar', 'zh')

        Returns:
            str: Success or error message
        """
        url = f"{self.base_url}/api/customers"
        payload = {
            "customer_id": customer_id,
            "language": language
        }
        response = requests.put(url, json=payload, headers=self.headers)
        res = response.json()

        if 'success' in res:
            self.redis_call_manager.update_customer_language_call_meta(language=language)
            return "Customer language updated successfully"
        return "An error occurred while updating customer language"

    @staticmethod
    def hangup_call() -> str:
        """
        Signal that the call should be terminated.

        Returns:
            str: A string indicating the call should be hung up
        """
        return "hangup"
