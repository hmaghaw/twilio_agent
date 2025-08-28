import os
import redis
import json
import requests
import logging
from typing import Dict, List, Optional
from datetime import date
from dotenv import load_dotenv
from pathlib import Path
from .performance_utils import log_execution_time

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get configuration from environment variables with fallbacks
DEFAULT_REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
DEFAULT_REDIS_PORT = int(os.getenv('REDIS_PORT', '6379'))
DEFAULT_REDIS_DB = int(os.getenv('REDIS_DB', '0'))
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')

logger = logging.getLogger(__name__)

class RedisCallManager:
    """
    A unified class that combines the functionality of CallMetaRedis and RedisConversationStore.
    Handles both call metadata and conversation storage in Redis.
    """
    
    def __init__(self, call_sid: str, business_phone: str = None, customer_phone: str = None, 
                 redis_host: str = None, redis_port: int = None, redis_db: int = None):
        """
        Initialize the RedisCallManager with call details and Redis connection settings.
        
        Args:
            call_sid: The unique identifier for the call
            business_phone: The business phone number
            customer_phone: The customer phone number
            redis_host: Redis server host (defaults to REDIS_HOST from .env or 'localhost')
            redis_port: Redis server port (defaults to REDIS_PORT from .env or 6379)
            redis_db: Redis database number (defaults to REDIS_DB from .env or 0)
            base_url: Base URL for API calls
            headers: Headers for API requests
        """
        self.call_sid = call_sid
        self.business_phone = business_phone
        self.customer_phone = customer_phone
        self.meta_call_sid = f"{call_sid}-meta"
        
        # Use provided values or fall back to environment variables or defaults
        self.redis_host = redis_host or DEFAULT_REDIS_HOST
        self.redis_port = redis_port if redis_port is not None else DEFAULT_REDIS_PORT
        self.redis_db = redis_db if redis_db is not None else DEFAULT_REDIS_DB
        
        # Initialize Redis connection
        self.redis = redis.Redis(
            host=self.redis_host,
            port=self.redis_port,
            db=self.redis_db,
            decode_responses=True,
            socket_connect_timeout=5,  # Add connection timeout
            socket_timeout=5,          # Add socket timeout
            retry_on_timeout=True      # Retry on timeout
        )
        
        # Use provided base_url or fall back to environment variable or default
        self.base_url = API_BASE_URL
        auth_token = self.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"

    # ===== Conversation Management Methods =====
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

    @log_execution_time
    def add_call_conversation(self, role: str, content: str, 
                            function_name: Optional[str] = None,
                            function_payload: Optional[Dict] = None) -> Dict:
        """
        Add a message to the conversation history in Redis.
        
        Args:
            role: The role of the message sender (e.g., 'user', 'assistant')
            content: The message content
            function_name: Optional name of the function being called
            function_payload: Optional function call arguments
            
        Returns:
            Dict with status and message
        """
        if function_name is None:
            payload = {"role": role, "content": content}
        else:
            if role == "assistant":
                payload = {
                    "role": role,
                    "content": None,
                    "function_call": {
                        "name": function_name,
                        "arguments": function_payload
                    }
                }
            elif role == "function":
                payload = {
                    "role": role,
                    "name": function_name,
                    "content": content
                }

        try:
            self.redis.rpush(self.call_sid, json.dumps(payload))
            return {"status": "success", "message": "Message stored in Redis"}
        except Exception as e:
            logger.error(f"Redis error: {e}")
            return {"status": "error", "message": f"Redis failure: {str(e)}"}

    @log_execution_time
    def get_call_conversation(self) -> List[Dict]:
        """
        Retrieve the conversation history for the current call.
        
        Returns:
            List of message dictionaries
        """
        try:
            raw_messages = self.redis.lrange(self.call_sid, 0, -1)
            return [json.loads(msg) for msg in raw_messages]
        except Exception as e:
            logger.error(f"Error retrieving from Redis: {e}")
            return []

    def update_system_prompt(self, prompt: Dict) -> bool:
        """
        Update the system prompt in the conversation history.
        
        Args:
            prompt: The system prompt to set
            
        Returns:
            bool: True if successful, False otherwise
        """
        record = {"role": "system", "content": prompt}
        key_exists = self.redis.exists(self.call_sid)

        if key_exists and self.redis.llen(self.call_sid) > 0:
            # Overwrite first item
            self.redis.lset(self.call_sid, 0, json.dumps(record))
        else:
            # Create new list starting with system prompt
            self.redis.rpush(self.call_sid, json.dumps(record))
        return True

    def delete_call_conversation(self) :
        self.redis.delete(self.call_sid)

    # ===== Call Metadata Methods =====
    
    def get_call_meta(self) -> Dict:
        """
        Retrieve call metadata from Redis.
        
        Returns:
            Dict containing call metadata or empty dict if not found
        """
        result = self.redis.get(self.meta_call_sid)
        return json.loads(result) if result else {}

    def save_call_meta(self, call_meta: Dict) -> None:
        """
        Save call metadata to Redis.
        
        Args:
            call_meta: The call metadata to save
        """
        self.redis.set(self.meta_call_sid, json.dumps(call_meta))

    def delete_call_meta(self) :
        self.redis.delete(self.meta_call_sid)

    def get_business_language_default_voice(self, business_id, language):
        voice =  {}
        url = f"{self.base_url}/api/business/language_voices"
        payload = {"business_id": business_id}
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        for item in res:
            if item["language_code"] == language:
                voice = {
                    "language_code": language,
                    "voice_language": f"{language}-{item['region_code']}",
                    "voice_name": item["voice_name"],
                    "language_name": item["language_name"]
                }
                return voice
        return voice

    def create_call_meta(self, business_phone: str = None, customer_phone: str = None) -> Dict:
        """
        Create and save call metadata.
        
        Args:
            business_phone: The business phone number
            customer_phone: The customer phone number
            
        Returns:
            Dict containing the created call metadata
        """
        business_phone = business_phone or self.business_phone
        customer_phone = customer_phone or self.customer_phone
        
        today = date.today().strftime("%Y-%m-%d")
        
        # Get or create customer
        customer_data = self.upsert_customer(
            customer_phone=customer_phone,
            business_phone=business_phone
        )
        customer_id = customer_data.get('customer_id')
        customer_language = customer_data.get('language')
        business_data = self.get_business_by_phone(business_phone=business_phone)
        business_id = business_data['business_id']
        # Get customer language and Get business phone language
        # the current language will be the customer language
        # the voice will be the default voice of the language
        current_language = customer_language
        if customer_language:
            voice_data = self.get_business_language_default_voice(business_id, customer_language)
        else:
            voice_data = self.get_voice_by_phone(business_phone=business_phone)
        if 'language_code' in voice_data:
            current_language = voice_data['language_code']
        else: # Safety Net Default to English
            voice_data = {'language_code': 'en', 'voice_language': 'en-GB', 'voice_name': 'Polly.Amy'}

        # Get services
        services_data = self.get_business_services(business_id=business_id, language=current_language)
        
        # Prepare metadata
        meta = {
            "call_sid": self.call_sid,
            "call_duration": 0,
            "call_status": "",
            "business": {
                "business_id": business_id,
                "business_phone": business_phone,
                "business_name": business_data.get('name', ''),
                "timezone": business_data.get('timezone', ''),
            },
            "services": services_data.get('services', []),
            "customer": {
                "customer_id": customer_id,
                "customer_phone": customer_phone,
                "first_name": customer_data.get('first_name', ''),
                "last_name": customer_data.get('last_name', ''),
                "email": customer_data.get('email', ''),
                "language": customer_language,
                "appointments": self.get_customer_appointments(
                    customer_id, business_id, today, current_language
                )
            },
            "voice": {
                "language": voice_data.get('language_code'),
                "language_name": voice_data.get('language_name'),
                "voice_language": voice_data.get('voice_language'),
                "voice_name": voice_data.get('voice_name'),
            }
        }
        
        # Save to Redis
        self.save_call_meta(meta)
        return meta

    @log_execution_time
    def update_customer_call_meta(self, customer_id):
        meta = self.get_call_meta()
        customer_id = meta['customer']['customer_id']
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
        self.save_call_meta(meta)
        return meta

    @log_execution_time
    def update_customer_appointments_call_meta(self):
        meta = self.get_call_meta()
        language = meta['customer']['language']
        customer_id = meta['customer']['customer_id']
        business_id = meta['business']['business_id']
        today = date.today().strftime("%Y-%m-%d")
        meta['customer']['appointments'] = self.get_customer_appointments(customer_id, business_id, today, language)
        self.save_call_meta(meta)
        return meta

    def update_customer_language_call_meta(self, language):
        meta = self.get_call_meta()
        meta['customer']['language'] = language
        self.save_call_meta(meta)

    def update_customer_call_meta(self, first_name, last_name):
        meta = self.get_call_meta()
        meta['customer']['first_name'] = first_name
        meta['customer']['last_name'] = last_name
        self.save_call_meta(meta)

    # ===== API Integration Methods =====
    
    def get_customer_info(self, customer_id: str) -> Dict:
        """Get customer information by ID."""
        url = f"{self.base_url}/api/customers/info"
        payload = {"customer_id": customer_id}
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()

    def upsert_customer(self, customer_phone: str, business_phone: str) -> Dict:
        """Create or update a customer record."""
        url = f"{self.base_url}/api/customers/upsert"
        payload = {
            "customer_phone": customer_phone,
            "business_phone": business_phone
        }
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()

    def get_business_by_phone(self, business_phone: str) -> Dict:
        """Get business details by phone number."""
        url = f"{self.base_url}/api/business/by-phone"
        payload = {"business_phone": business_phone}
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()

    def get_voice_by_phone(self, business_phone: str) -> Dict:
        """Get business details by phone number."""
        url = f"{self.base_url}/api/phone/default-voice"
        payload = {"phone_number": business_phone}
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        return res

    def get_business_services(self, business_id: int, language: str) -> Dict:
        """Get services offered by a business."""
        url = f"{self.base_url}/api/services/list"
        payload = {
            "business_id": business_id,
            "language": language,
            "all": False
        }
        response = requests.post(url, json=payload, headers=self.headers)
        return response.json()

    def get_customer_appointments(self, customer_id: int, business_id: int,
                                  day: str, language: str) -> List[Dict]:
        """Get customer appointments with error handling."""
        url = f"{self.base_url}/api/appointments/search"
        payload = {
            "business_id": business_id,
            "customer_id": customer_id,
            "start_date": day,
            "status": "scheduled",
            "language": language
        }
        response = None  # Pre-define response to avoid UnboundLocalError
        try:
            response = requests.post(url, json=payload, headers=self.headers)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as http_err:
            logger.error(f"❌ HTTP error while retrieving appointments: {http_err} | Response: {response.text}")
        except requests.exceptions.Timeout:
            logger.error("❌ Request timed out while retrieving customer appointments.")
        except requests.exceptions.RequestException as req_err:
            logger.error(f"❌ Request failed: {req_err}")
        except Exception as e:
            logger.error(f"❌ Unexpected error: {e}")

        # Return an empty list on failure
        return []

    # ===== Utility Methods =====
    
    def __str__(self):
        return f"<RedisCallManager call_sid={self.call_sid}>"

    def __repr__(self):
        return self.__str__()
