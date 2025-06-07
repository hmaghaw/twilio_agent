import os
import httpx
from datetime import datetime
from openai import OpenAI
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Create a custom HTTP client
http_client = httpx.Client(
    timeout=60.0,
    follow_redirects=True,
)

# Initialize the OpenAI client with the custom HTTP client
client = OpenAI(
    api_key=os.getenv('OPENAI_API_KEY'),
    http_client=http_client,
)

def get_current_time() -> str:
    """Returns the current date and time in a human-readable format"""
    return datetime.now().strftime('%A, %B %d, %Y at %I:%M:%S %p')

def handle_tool_call(tool_name: str, arguments: Dict[str, Any]) -> str:
    """
    Handles tool calls from the OpenAI API.
    
    Args:
        tool_name: Name of the tool being called
        arguments: Arguments passed to the tool
        
    Returns:
        str: The result of the tool call
    """
    if tool_name == "get_current_time":
        return get_current_time()
    return f"Error: Unknown tool - {tool_name}"

def get_ai_response(messages: List[Dict[str, str]]) -> str:
    """
    Gets a response from OpenAI, handling tool calls if needed.
    
    Args:
        messages: List of message dictionaries with 'role' and 'content'
        
    Returns:
        str: The final response content
    """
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
