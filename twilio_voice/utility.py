import requests
from typing import Dict, List, Optional, Any, Union, Tuple, Callable
from datetime import datetime, date
import json

# Base configuration
BASE_URL = "http://127.0.0.1:5000/api"
HEADERS = {
    "Content-Type": "application/json"
    #,"Authorization": ""  # Will be set by set_auth_token
}


def set_auth_token(token: str):
    """Set the JWT token for authentication."""
    HEADERS["Authorization"] = f"Bearer {token}"

def get_call_meta(call_sid, business_phone, customer_phone):
    url = f"{BASE_URL}/call-history/read"
    request_body= {"call_sid": call_sid}
    response = requests.post(url, json=request_body, headers=HEADERS)
    res = response.json()
    if res['exists']:
        return res['meta']
    else:
        meta=create_call_meta(call_sid=call_sid, business_phone=business_phone, customer_phone=customer_phone)
        return meta

def create_call_meta(call_sid, business_phone, customer_phone):
    result = upsert_customer(customer_phone=customer_phone, business_phone=business_phone)
    customer_id = result['customer_id']
    email = result['email']
    first_name = result['first_name']
    last_name = result['last_name']
    result = get_business_by_phone(business_phone=business_phone)
    business_id = result['business_id']
    business_name = result['name']  # Add this line to get the business name from the result of get_business_by_phoneu

    result = get_business_messages(business_id=business_id)
    messages = result['messages']  # Assuming the response still contains greeting_text

    result = get_business_services(business_id=business_id)
    services = result['services']  # Add this line to get the services from the result of get_business_servicese

    meta = {"business": {
        "business_id": business_id,
        "business_phone": business_phone,
        "business_name": business_name,
    },
        "services": services,
        "messages": messages,
        "customer": {
            "customer_id": customer_id,
            "customer_phone": customer_phone,
            "first_name": first_name,
            "last_name": last_name,
            "email": email
        }
    }
    request_body = {
        "call_sid": call_sid,
        "meta": meta
    }
    url = f"{BASE_URL}/call-history/create"
    response = requests.post(url, json=request_body, headers=HEADERS)
    return meta


def add_call_conversation(call_sid, role, content, function_name=None, function_call=None):
    """
    Add a message to the conversation history for a specific call SID.

    Args:
        call_sid: The unique identifier for the call
        role: The role of the message sender (e.g., 'system', 'user', 'assistant')
        content: The content of the message
        function_name: Optional name of the function being called
        function_call: Optional function call details

    Returns:
        Dict containing the status of the operation or error message
    """
    url = f"{BASE_URL}/call-history/conversation/add"
    payload = {
        "call_sid": call_sid,
        "role": role,
        "content": content
    }

    if function_name:
        payload["name"] = function_name
    if function_call:
        payload["function_call"] = function_call

    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def get_call_conversation(call_sid):
    """
    Retrieve and format the conversation history for a specific call.

    Args:
        call_sid: The unique identifier for the call

    Returns:
        List of dictionaries containing formatted conversation history with keys:
        - role: The role of the message sender
        - content: The message content
        - name: Optional function name (for function calls)
        - function_call: Optional function call details
    """
    conversation = list_call_conversation(call_sid)
    if 'error' in conversation:
        return []

    formatted_history = []
    for message in conversation['items']:
        formatted_message = {
            'role': message.get('role'),
            'content': message.get('content', '')
        }

        if message['name'] is not None:
            formatted_message['name'] = message['name']

        if message['function_call'] is not None:
            formatted_message['function_call'] = message['function_call']

        formatted_history.append(formatted_message)

    return formatted_history


# Business Endpoints
def get_business_by_phone(business_phone: str):
    """
    Get business details by phone number.
    
    Args:
        business_phone: The phone number of the business in E.164 format
        
    Returns:
        Dict containing business details or error message
    """
    url = f"{BASE_URL}/business/by-phone"
    payload = {"business_phone": business_phone}
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def get_business_services(business_id: int):
    """
    Get all services offered by a business.
    
    Args:
        business_id: ID of the business
        
    Returns:
        List of services offered by the business
    """
    url = f"{BASE_URL}/business/services"
    payload = {"business_id": business_id}
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def get_business_messages(business_id: int):
    """
    Get messages information for a business.
    
    Args:
        business_id: ID of the business
        
    Returns:
        Dict with messages information
    """
    url = f"{BASE_URL}/business/messages"
    payload = {"business_id": business_id}
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()


def upsert_customer(
        customer_phone: str,
        business_phone: str
):
    url = f"{BASE_URL}/customers/upsert"
    payload = {
        "customer_phone": customer_phone,
        "business_phone": business_phone
    }

    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def list_call_conversation(call_sid):
    """
    List conversation history for a specific call SID.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        Dict containing the conversation history or error message
    """
    url = f"{BASE_URL}/call-history/conversation/list"
    payload = {
        "call_sid": call_sid
    }
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()
#
#
# result = get_call_meta("hany123",business_phone="+16473605789", customer_phone="+16476248506")
# pass

# result = get_call_conversation("CAde6ed3f8c017ac2c419f92d43b14bc80")
# pass

# result = add_call_conversation(call_sid="mycall001", role="user", content="This is a test")
# pass