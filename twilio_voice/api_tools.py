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


# Appointment Endpoints
def create_appointment(
    business_id: int,
    customer_id: int,
    service_id: int,
    start_time: Union[str, datetime],
    **kwargs
):
    """
    Create a new appointment.
    
    Args:
        business_id: ID of the business
        customer_id: ID of the customer
        service_id: ID of the service
        start_time: Start time in ISO 8601 format
        **kwargs: Additional appointment fields
        
    Returns:
        Dict containing the created appointment or error details
    """
    url = f"{BASE_URL}/appointments"
    payload = {
        "business_id": business_id,
        "customer_id": customer_id,
        "service_id": service_id,
        "start_time": start_time.isoformat() if isinstance(start_time, datetime) else start_time,
        **kwargs
    }
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def search_appointments(
    business_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    start_date: Optional[Union[str, date]] = None,
    end_date: Optional[Union[str, date]] = None,
    status: Optional[str] = None,
    **kwargs
):
    """
    Search for appointments based on criteria.
    
    Args:
        business_id: Filter by business ID
        customer_id: Filter by customer ID
        start_date: Start date for filtering
        end_date: End date for filtering
        status: Filter by appointment status
        **kwargs: Additional filter parameters
        
    Returns:
        List of matching appointments
    """
    url = f"{BASE_URL}/appointments/search"
    payload = {k: v for k, v in {
        "business_id": business_id,
        "customer_id": customer_id,
        "start_date": start_date.isoformat() if isinstance(start_date, date) else start_date,
        "end_date": end_date.isoformat() if isinstance(end_date, date) else end_date,
        "status": status,
        **kwargs
    }.items() if v is not None}
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def update_appointment(
    appointment_id: int,
    **kwargs
):
    """
    Update an existing appointment.
    
    Args:
        appointment_id: ID of the appointment to update
        **kwargs: Fields to update (service_id, start_time, status, etc.)
        
    Returns:
        Dict with the updated appointment or error details
    """
    url = f"{BASE_URL}/appointments"
    payload = {"id": appointment_id, **kwargs}
    
    response = requests.put(url, json=payload, headers=HEADERS)
    return response.json()

def cancel_appointment(appointment_id: int):
    """
    Cancel an appointment.
    
    Args:
        appointment_id: ID of the appointment to cancel
        
    Returns:
        Dict with status message
    """
    url = f"{BASE_URL}/appointments"
    payload = {"id": appointment_id}
    
    response = requests.delete(url, json=payload, headers=HEADERS)
    return response.json()

# Availability Endpoints
def check_availability(
    business_phone: str,
    service_id: int,
    date_str: Union[str, date],
    view: str = "day",
    **kwargs
):
    """
    Check available time slots.
    
    Args:
        business_phone: Business phone number
        service_id: ID of the service
        date_str: Date to check availability for
        view: 'day' or 'week' view
        **kwargs: Additional parameters
        
    Returns:
        Dict with available time slots
    """
    url = f"{BASE_URL}/availability"
    date_value = date_str.isoformat() if isinstance(date_str, date) else date_str
    payload = {
        "business_phone": business_phone,
        "service_id": service_id,
        "date": date_value,
        "view": view,
        **kwargs
    }
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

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

# Customer Endpoints
def create_customer(
    business_id: int,
    customer_phone: str,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
    email: Optional[str] = None,
    **kwargs
):
    """
    Create a new customer.
    
    Args:
        business_id: ID of the business
        customer_phone: Customer's phone number
        first_name: Customer's first name
        last_name: Customer's last name
        email: Customer's email
        **kwargs: Additional customer fields
        
    Returns:
        Dict with created customer or error details
    """
    url = f"{BASE_URL}/customers"
    payload = {
        "business_id": business_id,
        "customer_phone": customer_phone,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        **kwargs
    }
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def find_or_create_customer(
    customer_phone: str,
    business_phone: str,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
    email: Optional[str] = None,
    **kwargs
):
    """
    Find or create a customer by phone number.
    
    Args:
        customer_phone: Customer's phone number
        business_phone: Business phone number
        first_name: Customer's first name
        last_name: Customer's last name
        email: Customer's email
        **kwargs: Additional customer fields
        
    Returns:
        Dict with customer information
    """
    url = f"{BASE_URL}/customers/upsert"
    payload = {
        "customer_phone": customer_phone,
        "business_phone": business_phone,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        **kwargs
    }
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()

def update_customer(
    customer_id: int,
    **kwargs
):
    """
    Update an existing customer.
    
    Args:
        customer_id: ID of the customer to update
        **kwargs: Fields to update (first_name, last_name, email, etc.)
        
    Returns:
        Dict with updated customer or error details
    """
    url = f"{BASE_URL}/customers"
    payload = {"id": customer_id, **kwargs}
    
    response = requests.put(url, json=payload, headers=HEADERS)
    return response.json()


def create_call_history(call_data: dict) -> dict:
    """
    Create a new call history entry.
    
    Args:
        call_data: Dictionary containing call details including:
            - call_sid: The unique identifier for the call
            - meta: Dictionary containing call metadata
            
    Returns:
        Dict with the created call history entry or error details
    """
    url = f"{BASE_URL}/call-history/create"
    response = requests.post(url, json=call_data, headers=HEADERS)
    return response.json()


def get_call_meta(call_sid, business_phone, customer_phone):
    res = get_call_history(call_sid)
    if res['exists']:
        return res['meta']
    else:
        result = find_or_create_customer(customer_phone=customer_phone, business_phone=business_phone)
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
                "first_name": first_name,
                "last_name": last_name,
                "email": email
            }
        }
        request_body = {
            "call_sid": call_sid,
            "meta": meta
        }

        # Create call history entry
        call_history_result = create_call_history(request_body)

        return request_body['meta']

def get_call_history(call_sid: str) -> dict:
    """
    Retrieve call history by call SID.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        Dict containing the call history details or error message
    """
    url = f"{BASE_URL}/call-history/read"
    payload = {"call_sid": call_sid}
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()


def list_call_conversation(call_sid: str):
    """
    List conversation history for a specific call SID.
    
    Args:
        call_sid: The unique identifier for the call
        
    Returns:
        Dict containing the conversation history or error message
    """
    url = f"{BASE_URL}/call-history/conversation/list"
    payload = {"call_sid": call_sid}
    
    response = requests.post(url, json=payload, headers=HEADERS)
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
    url = f"{BASE_URL}/call-history/conversation/add"
    payload = {
        "call_sid": call_sid,
        "role": role,
        "content": content,
        "name": function_name,
        "function_call": function_call
    }
    
    response = requests.post(url, json=payload, headers=HEADERS)
    return response.json()


def get_formatted_conversation_history(call_sid: str) -> List[Dict[str, Any]]:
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
    formatted_history = []
    try:
        # Get the raw conversation history
        history = list_call_conversation(call_sid)
        conversation = history['items']
        # Format each message in the history
        for message in conversation:
            formatted_message = {
                'role': message.get('role'),
                'content': message.get('content'),
                'name': message.get('name'),
                'function_call': message.get('function_call')
            }
            # Remove None values
            formatted_message = {k: v for k, v in formatted_message.items() if v is not None}
            formatted_history.append(formatted_message)
            
    except Exception as e:
        print(f"Error retrieving conversation history: {str(e)}")
    
    return formatted_history


# Helper function to handle date/time serialization
class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        return super().default(obj)
