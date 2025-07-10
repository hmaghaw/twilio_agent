import json
import logging
import os
import random
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Union

import httpx
import openai
from dotenv import load_dotenv
from openai import OpenAI
import requests
# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Constants
DEFAULT_MODEL_NAME = "gpt-4o-mini"
DEFAULT_MAX_TOKENS = 150
DEFAULT_TEMPERATURE = 0.7
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_BASE_URL = "http://127.0.0.1:5000/api"
HEADERS = {
    "Content-Type": "application/json"
    #,"Authorization": ""  # Will be set by set_auth_token
}


class ConversationManager():
    def __init__(self, call_sid):
        self.call_sid = call_sid

        self.headers = {
                "Content-Type": "application/json"
                #,"Authorization": ""  # Will be set by set_auth_token
            }

        self.api_key = os.getenv('OPENAI_API_KEY')
        if not self.api_key:
            raise ValueError("OpenAI API key is required. Set OPENAI_API_KEY environment variable.")

        self.model_name = os.getenv('OPENAI_MODEL', DEFAULT_MODEL_NAME)
        self.max_tokens = int(os.getenv('OPENAI_MAX_TOKENS', DEFAULT_MAX_TOKENS))
        self.temperature = float(os.getenv('OPENAI_TEMPERATURE', DEFAULT_TEMPERATURE))
        self.max_retries = int(os.getenv('OPENAI_MAX_RETRIES', DEFAULT_MAX_RETRIES))
        self.timeout_seconds = int(os.getenv('OPENAI_TIMEOUT_SECONDS', DEFAULT_TIMEOUT_SECONDS))
        self.base_url = os.getenv('API_BASE_URL', DEFAULT_BASE_URL)

        # Initialize OpenAI client with custom HTTP client for better timeout handling
        self.client = OpenAI(
            api_key=self.api_key,
            http_client=httpx.Client(
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
            )
        )

        self.call_messages = self.initiate_system_prompt()


    def _load_functions(self) -> list:
        """Load function definitions from JSON configuration file."""
        try:
            config_path = os.path.join(os.path.dirname(__file__), 'config', 'functions.json')
            with open(config_path, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning("Functions configuration file not found. Function calling will be disabled.")
            return []
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in functions configuration: {e}")
            return []

    def initiate_system_prompt(self) :
        # If there is no call conversation history. Add the system prompt to the history
        messages = self.get_call_conversation()
        if len(messages) == 0:
            try:

                # Get the directory of the current script
                script_dir = os.path.dirname(os.path.abspath(__file__))
                prompt_path = os.path.join(script_dir, 'prompts', 'system_prompt.txt')

                with open(prompt_path, 'r', encoding='utf-8') as f:
                    system_prompt = f.read().strip()

                self.add_call_conversation(call_sid=self.call_sid, role="system", content=system_prompt)

                return True
            except FileNotFoundError:
                logger.error("System prompt file not found. Using default prompt.")
                default_prompt = "You are a helpful assistant."
                self.add_call_conversation(call_sid=self.call_sid, role="system", content=default_prompt)
            except Exception as e:
                logger.error(f"Error initializing system prompt: {str(e)}")
                raise

        else:
            return False

    def add_call_conversation(self, call_sid: str, role: str, content: str,
                           function_name: Optional[str] = None,
                           function_call: Optional[Dict] = None) -> Dict:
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
        url = f"{self.base_url}/call-history/conversation/add"
        payload = {
            "call_sid": call_sid,
            "role": role,
            "content": content
        }

        if function_name:
            payload["name"] = function_name
        if function_call:
            payload["function_call"] = function_call

        try:
            response = httpx.post(url, json=payload, headers=self.headers, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Error adding to conversation history: {str(e)}")
            return {"status": "error", "message": f"Failed to add to conversation history: {str(e)}"}

    def get_call_conversation(self):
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
        url = f"{DEFAULT_BASE_URL}/call-history/conversation/list"
        payload = {
            "call_sid": self.call_sid
        }
        response = requests.post(url, json=payload, headers=HEADERS)
        conversation = response.json()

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

    async def get_ai_reponse(self, functions=None):
        if functions is None:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=self.call_messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                timeout=self.timeout_seconds
            )
        else:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=self.call_messages,
                functions=functions,
                function_call="auto",
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                timeout=self.timeout_seconds
            )
        if len(self.call_messages) == 1:
            result =  response.choices[0].message.content
        else:
            result =  response.choices[0].message.content

        self.add_call_conversation(call_sid=self.call_sid, role="assistant", content=result)
        return result


        pass

    def process_user_input(self, user_input):
        self.add_call_conversation(call_sid=self.call_sid, role="user", content=user_input)
        response = self.get_ai_reponse()
        return response

# In this class the way it works is that the main function used is process_user_input. It takes the user_input and calls get_ai_reponse then retuens the result.
# This result can be used by Voice or by Text Chat.
# The history of each call is saved in a database table including the system prompt. and each time get_ai_reponse, the history of the call is retrived by calling
# get_call_conversation which calls the API /call-history/conversation/list with call_sid in the payload.
# The ConversationManager is initialized with the call_sid. and the call_messages is retrieved upon
# class Initialization of ConversationManager


# call_sid = "cli-session-a4270eb6"
# conversation = ConversationManager(call_sid)
# messages = conversation.get_call_conversation(call_sid)
# responses = conversation.get_ai_reponse(messages)
#
# call_sid = "cli-session-002"
# conversation = ConversationManager(call_sid)
#
# pass