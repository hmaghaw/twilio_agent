from datetime import date
import requests
import json
from conversation_manager.redis_conversation_store import RedisConversationStore
from .performance_utils import log_execution_time
@log_execution_time
class CallMetaRedis():
    def __init__(self, call_sid, business_phone, customer_phone):
        self.base_url = "http://127.0.0.1:5000/api"
        self.headers = {"Content-Type": "application/json"}
        self.call_sid = call_sid
        self.meta_call_sid = f"{call_sid}-meta"
        self.redis = RedisConversationStore()
        # self.call_meta = self.get_call_meta()
        # self.call_meta = self.create_call_meta(business_phone=business_phone,customer_phone=customer_phone)
        # self.save_call_meta()
        pass

    def get_call_meta(self):
        result = self.redis.redis.get(self.meta_call_sid)
        if result == None:
            return {}
        return json.loads(result)


    def save_call_meta(self, call_meta):
        self.redis.redis.set(self.meta_call_sid, json.dumps(call_meta))


    def create_call_meta(self, business_phone, customer_phone):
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

    def get_customer_info(self, customer_id):
        request_body = {
            "customer_id": customer_id
        }
        url = f"{self.base_url}/customers/info"
        response = requests.post(url, json=request_body, headers=self.headers)
        return response.json()

    def upsert_customer(self, customer_phone: str, business_phone: str):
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

    def get_business_by_phone(self, business_phone: str):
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

    def get_business_services(self, business_id: int, language):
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

    def get_customer_appointments(self, customer_id, business_id, day, language):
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