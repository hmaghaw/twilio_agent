import os
import json
import requests
from datetime import datetime
from typing import Dict, Any, List, Union
from enum import Enum
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Load environment variables
load_dotenv()

class FunctionName(str, Enum):
    GET_CURRENT_TIME = "get_current_time"
    GET_WEATHER = "get_weather"

def get_current_time() -> str:
    """Returns the current date and time in a human-readable format"""
    return datetime.now().strftime('%A, %B %d, %Y at %I:%M:%S %p')

def get_weather(location: str = None) -> str:
    """
    Get the current weather for a location.
    
    Args:
        location (str, optional): The city name. If not provided, tries to use IP geolocation.
        
    Returns:
        str: Weather information in a human-readable format
    """
    try:
        # For demo purposes, we'll use OpenWeatherMap API
        # You'll need to sign up at https://openweathermap.org/ and get an API key
        api_key = os.getenv('OPENWEATHER_API_KEY')
        if not api_key:
            return "Weather service is not properly configured. Please set OPENWEATHER_API_KEY in your environment variables."
            
        if not location:
            # Try to get location from IP
            try:
                response = requests.get('https://ipapi.co/json/')
                location_data = response.json()
                city = location_data.get('city', 'New York')
            except:
                city = 'New York'
        else:
            city = location
            
        # Get weather data
        base_url = "http://api.openweathermap.org/data/2.5/weather"
        params = {
            'q': city,
            'appid': api_key,
            'units': 'metric'  # For Celsius, use 'imperial' for Fahrenheit
        }
        
        response = requests.get(base_url, params=params)
        data = response.json()
        
        if response.status_code != 200:
            return f"Could not get weather for {city}. {data.get('message', 'Unknown error')}"
            
        # Format the weather information
        weather_desc = data['weather'][0]['description']
        temp = data['main']['temp']
        humidity = data['main']['humidity']
        wind_speed = data['wind']['speed']
        
        return (f"Current weather in {city}: {weather_desc}. "
                f"Temperature: {temp}°C, Humidity: {humidity}%, "
                f"Wind: {wind_speed} m/s")
                
    except Exception as e:
        return f"Error getting weather: {str(e)}"

def handle_tool_call(tool_name: str, arguments: Union[Dict[str, Any], str]) -> str:
    """
    Handles tool calls from the OpenAI API.
    
    Args:
        tool_name: Name of the tool being called
        arguments: Arguments passed to the tool (either dict or JSON string)
        
    Returns:
        str: The result of the tool call
    """
    try:
        # Convert string arguments to dict if needed
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                return f"I'm sorry, I had trouble understanding the request. Could you please rephrase?"
        
        # Convert tool_name to FunctionName enum (this validates the tool name)
        try:
            tool_name = FunctionName(tool_name)
        except ValueError:
            return f"I'm sorry, I don't have a tool called '{tool_name}'"
        
        # Call the appropriate function based on the tool name
        if tool_name == FunctionName.GET_CURRENT_TIME:
            return get_current_time()
            
        elif tool_name == FunctionName.GET_WEATHER:
            location = arguments.get('location')
            return get_weather(location)
        
        return f"I'm sorry, I don't know how to handle the tool: {tool_name}"
            
    except Exception as e:
        return f"I'm sorry, I encountered an error while processing your request: {str(e)}"

# Define the tools/functions that can be called by the AI
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": FunctionName.GET_CURRENT_TIME,
            "description": "Get the current date and time",
        }
    },
    {
        "type": "function",
        "function": {
            "name": FunctionName.GET_WEATHER,
            "description": "Get the current weather for a location",
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "description": "The city name, e.g., 'New York'. If not provided, will try to use your current location."
                    }
                },
                "required": []
            }
        }
    }
]

def get_ai_response(openai_client, messages: List[Dict[str, str]]) -> str:
    """
    Gets a response from OpenAI, handling tool calls if needed.
    
    Args:
        openai_client: The OpenAI client instance
        messages: List of message dictionaries with 'role' and 'content'
        
    Returns:
        str: The final response content
    """
    try:
        # Make the initial API call
        response = openai_client.chat.completions.create(
            model="gpt-3.5-turbo",  # Using the latest recommended model
            messages=messages,
            tools=TOOLS,
            tool_choice="auto"  # Let the model decide whether to call a function
        )
        
        response_message = response.choices[0].message
        
        # Check if the model wants to call a function
        if response_message.tool_calls:
            # Process each tool call
            for tool_call in response_message.tool_calls:
                if tool_call.type == "function":
                    function_name = tool_call.function.name
                    try:
                        function_args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        return "I'm sorry, I had trouble processing that request. Could you please rephrase?"
                    
                    # Call the function
                    function_response = handle_tool_call(function_name, function_args)
                    
                    # Add the function response to the messages
                    messages.append({
                        "tool_call_id": tool_call.id,
                        "role": "tool",
                        "name": function_name,
                        "content": function_response,
                    })
            
            # Get a new response with the function responses
            second_response = openai_client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=messages,
            )
            return second_response.choices[0].message.content or "I don't have a response for that."
        
        # If no function call, return the model's response
        return response_message.content or "I don't have a response for that."
        
    except Exception as e:
        return f"I'm sorry, I encountered an error: {str(e)}"
    response = client.chat.completions.create(
        model="gpt-4-turbo-preview",
        messages=messages,
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "get_current_time",
                    "description": "Get the current date and time",
                    "parameters": {"type": "object", "properties": {}}
                }
            }
        ],
        tool_choice="auto"
    )
    
    response_message = response.choices[0].message
    
    # Check if the model wants to call a tool
    if hasattr(response_message, 'tool_calls') and response_message.tool_calls:
        tool_call = response_message.tool_calls[0]
        tool_name = tool_call.function.name
        
        # Handle the tool call
        tool_response = handle_tool_call(
            tool_name,
            eval(tool_call.function.arguments) if tool_call.function.arguments else {}
        )
        
        # Add the tool response to the messages
        messages.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": tool_call.id, "type": "function", "function": {"name": tool_name, "arguments": tool_call.function.arguments}}
        ]})
        messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})
        
        # Get a new response with the tool response included
        return get_ai_response(messages)
    
    return response_message.content

def main():
    """Main function to run the chat interface"""
    print("AI Assistant initialized. Type 'quit' to exit.")
    messages = [
        {"role": "system", "content": "You are a helpful assistant with access to the current time. If asked about the time, use the get_current_time tool."}
    ]
    
    while True:
        user_input = input("\nYou: ")
        if user_input.lower() == 'quit':
            break
            
        messages.append({"role": "user", "content": user_input})
        
        try:
            response = get_ai_response(messages)
            print(f"\nAssistant: {response}")
            messages.append({"role": "assistant", "content": response})
        except Exception as e:
            print(f"\nError: {str(e)}")

if __name__ == "__main__":
    if not os.getenv('OPENAI_API_KEY'):
        print("Error: OPENAI_API_KEY environment variable not set.")
        print("Please set it with: set OPENAI_API_KEY=your_api_key_here (Windows)")
        print("Or: export OPENAI_API_KEY=your_api_key_here (Linux/Mac)")
    else:
        main()
