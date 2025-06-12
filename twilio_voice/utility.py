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
    params = {"phone": business_phone}
    
    response = requests.get(url, params=params, headers=HEADERS)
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
    params = {"business_id": business_id}
    
    response = requests.get(url, params=params, headers=HEADERS)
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
    params = {"business_id": business_id}
    
    response = requests.get(url, params=params, headers=HEADERS)
    return response.json()

def create_call_history(call_data: dict):
    """
    Create a new call history entry.
    
    Args:
        call_data: Dictionary containing call details including:
            - call_sid: The unique identifier for the call
            - meta: Dictionary containing call metadata
            
    Returns:
        Dict with the created call history entry or error details
    """
    url = f"{BASE_URL}/call-history"
    response = requests.post(url, json=call_data, headers=HEADERS)
    return response.json()

def get_call_meta(call_sid, business_phone, customer_phone):
    """
    Get call metadata.
    
    Args:
        call_sid: The unique identifier for the call
        business_phone: Business phone number
        customer_phone: Customer's phone number
        
    Returns:
        Dict containing call metadata
    """
    business = get_business_by_phone(business_phone)
    if not business or 'error' in business:
        return {"error": f"Business with phone {business_phone} not found"}
        
    business_id = business['business_id']
    
    # Find or create customer
    from ai_tools import find_or_create_customer
    customer = find_or_create_customer(
        customer_phone=customer_phone,
        business_phone=business_phone
    )
    
    if 'error' in customer:
        return customer
        
    customer_id = customer['id']
    
    # Create or update call history
    call_history = create_call_history({
        "call_sid": call_sid,
        "business_id": business_id,
        "customer_id": customer_id,
        "meta": {
            "business_phone": business_phone,
            "customer_phone": customer_phone,
            "start_time": datetime.utcnow().isoformat()
        }
    })
    
    return {
        "business_id": business_id,
        "customer_id": customer_id,
        "call_sid": call_sid,
        "call_history": call_history
    }

def get_call_history(call_sid: str):
    """
    Retrieve call history by call SID.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        Dict containing the call history details or error message
    """
    url = f"{BASE_URL}/call-history/{call_sid}"
    response = requests.get(url, headers=HEADERS)
    return response.json()

def list_call_conversation(call_sid: str):
    """
    List conversation history for a specific call SID.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        Dict containing the conversation history or error message
    """
    url = f"{BASE_URL}/call-history/{call_sid}/conversation"
    response = requests.get(url, headers=HEADERS)
    return response.json()

def add_call_conversation(call_sid: str, role: str, content: str, function_name=None, function_call=None):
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
    url = f"{BASE_URL}/call-history/{call_sid}/conversation"
    payload = {
        "role": role,
        "content": content
    }
    
    if function_name:
        payload["name"] = function_name
    if function_call:
        payload["function_call"] = function_call
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def get_formatted_conversation_history(call_sid: str):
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
    for message in conversation.get('messages', []):
        formatted_message = {
            'role': message.get('role'),
            'content': message.get('content', '')
        }
        
        if 'name' in message:
            formatted_message['name'] = message['name']
            
        if 'function_call' in message:
            formatted_message['function_call'] = message['function_call']
            
        formatted_history.append(formatted_message)
    
    return formatted_history

# Helper function to handle date/time serialization
class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        return super().default(obj)
