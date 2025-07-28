import requests
from typing import Dict, Any, Optional
from datetime import date

from .performance_utils import log_execution_time

class CallMeta:
    """
    A class to handle call metadata operations including business, customer, and service information.
    """
    
    def __init__(self, call_sid, base_url = "http://127.0.0.1:5000/api", language = "en"):
        """
        Initialize the CallMeta class with the base API URL.
        
        Args:
            base_url: Base URL for the API endpoints
        """
        self.call_sid = call_sid
        self.base_url = base_url
        self.headers = {
            "Content-Type": "application/json"
            # "Authorization": ""  # Will be set by set_auth_token
        }
        self.language = language
    
    def set_auth_token(self, token: str) -> None:
        """
        Set the JWT token for authentication.
        
        Args:
            token: JWT token for authentication
        """
        self.headers["Authorization"] = f"Bearer {token}"
    
    @log_execution_time
    def get_call_meta(self, call_sid: str, business_phone: str, customer_phone: str, is_business_admin=False) -> Dict[str, Any]:
        """
        Get call metadata. If it doesn't exist, create it.
        
        Args:
            call_sid: Unique identifier for the call
            business_phone: Business phone number in E.164 format
            customer_phone: Customer phone number in E.164 format
            
        Returns:
            Dictionary containing call metadata
        """
        url = f"{self.base_url}/call-meta/read"
        request_body = {"call_sid": call_sid}
        response = requests.post(url, json=request_body, headers=self.headers)
        res = response.json()
        
        if res.get('exists'):
            return res['meta']
        else:
            if is_business_admin:
                return self.create_business_admin_call_meta(call_sid, business_phone, customer_phone)
            else:
                return self.upsert_customer_call_meta(call_sid, business_phone, customer_phone)

    def create_business_admin_call_meta(self, call_sid: str, business_phone: str, customer_phone: str) -> Dict[str, Any]:
        # Get business info
        business_data = self.get_business_by_phone(business_phone=business_phone)

        # Get business messages and services
        business_id = business_data['business_id']
        today = date.today().strftime("%Y-%m-%d")
        # Prepare metadata
        meta = {
            "business": {
                "business_id": business_id,
                "business_phone": business_phone,
                "business_name": business_data.get('name', ''),
            },
            "business_admin": {
                "phone_number": customer_phone
            },
            "today": today

        }

        # Save to API
        request_body = {
            "call_sid": call_sid,
            "meta": meta
        }
        url = f"{self.base_url}/call-meta/create"
        response = requests.post(url, json=request_body, headers=self.headers)

        return meta
    def get_customer_meta(self, customer_id):
        pass

    @log_execution_time
    def get_customer_info(self, customer_id):
        request_body = {
            "customer_id": customer_id
        }
        url = f"{self.base_url}/customers/info"
        response = requests.post(url, json=request_body, headers=self.headers)
        return response.json()

    @log_execution_time
    def update_customer_call_meta(self, call_sid, call_meta, customer_id):
        meta = call_meta
        business_id = meta['business']['business_id']
        today = date.today().strftime("%Y-%m-%d")
        customer_info = self.get_customer_info(customer_id)
        language = customer_info['customer']['language']
        meta['customer']['customer_phone'] = customer_info['customer']['customer_phone']
        meta['customer']['first_name'] = customer_info['customer']['first_name']
        meta['customer']['last_name'] = customer_info['customer']['last_name']
        meta['customer']['email'] = customer_info['customer']['email']
        meta['customer']['language'] = language
        meta['customer']['appointments'] = self.get_customer_appointments(customer_id, business_id, today, language)
        response = self.save_call_meta(call_sid=call_sid, meta=meta)
        return meta

    @log_execution_time
    def get_customer_call_meta(self, business_phone, customer_phone):
        today = date.today().strftime("%Y-%m-%d")
        customer_data = self.upsert_customer(
            customer_phone=customer_phone,
            business_phone=business_phone
        )
        customer_id = customer_data.get('customer_id')
        language = customer_data.get('language', 'en')

        business_data = self.get_business_by_phone(business_phone=business_phone)
        business_id = business_data['business_id']
        services_data = self.get_business_services(business_id=business_id, language=language)
        # Prepare metadata
        meta = {
            "business": {
                "business_id": business_id,
                "business_phone": business_phone,
                "business_name": business_data.get('name', ''),
            },
            "services": services_data.get('services', []),
            "customer": {
                "customer_id": customer_id,
                "customer_phone": customer_phone,
                "first_name": customer_data.get('first_name', ''),
                "last_name": customer_data.get('last_name', ''),
                "email": customer_data.get('email', ''),
                "language": language,
                "appointments": self.get_customer_appointments(customer_id, business_id, today, language)
            }
        }
        return meta
    @log_execution_time
    def save_call_meta(self, call_sid, meta):
        request_body = {
            "call_sid": call_sid,
            "meta": meta
        }
        url = f"{self.base_url}/call-meta/create"
        response = requests.post(url, json=request_body, headers=self.headers)
        return response.json()

    def upsert_customer_call_meta(self, call_sid, business_phone, customer_phone, language=None) -> Dict[str, Any]:
        """
        Create new call metadata.
        
        Args:
            call_sid: Unique identifier for the call
            business_phone: Business phone number in E.164 format
            customer_phone: Customer phone number in E.164 format
            
        Returns:
            Dictionary containing the created call metadata
        """
        # Get or create customer
        meta = self.get_customer_call_meta(business_phone=business_phone, customer_phone=customer_phone)
        response = self.save_call_meta(call_sid=call_sid, meta=meta)
        # # Save to API
        # request_body = {
        #     "call_sid": call_sid,
        #     "meta": meta
        # }
        # url = f"{self.base_url}/call-meta/create"
        # response = requests.post(url, json=request_body, headers=self.headers)
        
        return meta

    @log_execution_time
    def get_customer_appointments(self, customer_id, business_id, day, language) -> Dict[str, Any]:
        """
        Get customer appointments from the API.

        Args:
            customer_id: ID of the customer
            business_id: ID of the business
            day: Date to search appointments for (YYYY-MM-DD format)
            language: Language for the response

        Returns:
            Dict containing customer appointments data
        """
        url = f"{self.base_url}/appointments/search"
        payload = {
            "business_id": business_id,
            "customer_id": customer_id,
            "start_date": day,
            "status": "scheduled",
            "language": language
        }
        response = requests.post(url, json=payload, headers=self.headers)
        result = response.json()
        return result

    def get_business_by_phone(self, business_phone: str) -> Dict[str, Any]:
        """
        Get business details by phone number.
        
        Args:
            business_phone: The phone number of the business in E.164 format
            
        Returns:
            Dict containing business details
        """
        url = f"{self.base_url}/business/by-phone"
        payload = {"business_phone": business_phone}
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()
    
    def get_business_services(self, business_id: int, language) -> Dict[str, Any]:
        """
        Get all services offered by a business.
        
        Args:
            business_id: ID of the business
            
        Returns:
            Dict containing services information
        """
        url = f"{self.base_url}/business/services"
        payload = {"business_id": business_id,
                   "language": language}
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()
    
    def get_business_messages(self, business_id: int) -> Dict[str, Any]:
        """
        Get messages information for a business.
        
        Args:
            business_id: ID of the business
            
        Returns:
            Dict with messages information
        """
        url = f"{self.base_url}/business/messages"
        payload = {"business_id": business_id}
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()
    
    def upsert_customer(self, customer_phone: str, business_phone: str) -> Dict[str, Any]:
        """
        Create or update a customer record.
        
        Args:
            customer_phone: Customer's phone number in E.164 format
            business_phone: Business phone number in E.164 format
            
        Returns:
            Dict containing customer information
        """
        url = f"{self.base_url}/customers/upsert"
        payload = {
            "customer_phone": customer_phone,
            "business_phone": business_phone
        }
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()

    def get_sms_sid(self, business_phone, customer_phone, expiry_minutes):
        url = f"{self.base_url}/call-meta/get_sms_sid"
        payload = {
            "customer_phone": customer_phone,
            "business_phone": business_phone,
            "expiry_minutes": expiry_minutes
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        message_sid = res['sms_id']
        return message_sid