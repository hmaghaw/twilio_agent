import json
import logging
import os
from pathlib import Path
from typing import Dict, Optional
import requests
import langid
from .performance_utils import log_execution_time

import httpx
from dotenv import load_dotenv
from openai import OpenAI
from datetime import datetime
from zoneinfo import ZoneInfo  # Python 3.9+

# Import the CallMeta class from the twilio_voice package
#from conversation_manager.call_meta import CallMeta
from conversation_manager.prompt_general import GeneralPrompt
from conversation_manager.prompt_restaurant import RestaurantPrompt
from conversation_manager.redis_call_manager import RedisCallManager
from . import utils

from mcp import ClientSession
from mcp.client.session import ClientSession as BaseClientSession

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Get configuration from environment variables with fallbacks
DEFAULT_MODEL_NAME = os.getenv("DEFAULT_MODEL_NAME", "gpt-4o-mini")
DEFAULT_MAX_TOKENS = os.getenv("DEFAULT_MAX_TOKENS", 12800)
DEFAULT_TEMPERATURE = float(os.getenv("DEFAULT_TEMPERATURE", 0.7))
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT_SECONDS = 30
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')

class ConversationManager():
    @log_execution_time
    def __init__(self, call_sid, business_phone, customer_phone):
        # Initialize the CallMeta parent class
        self.mcp_url = "https://mcp.polydial.com"
        self.call_sid = call_sid
        self.business_phone = business_phone
        self.customer_phone = customer_phone
        self.supported_languages = ["ar", "en", "fr", "zh"]


        self.mcp_session = None
        self.mcp_transport = None  # Store transport for cleanup


        # Set auth token if available
        auth_token = utils.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"
            
        # Initialize RedisCallManager
        self.redis = RedisCallManager(
            call_sid=call_sid,
            business_phone=business_phone,
            customer_phone=customer_phone
        )
        
        # Set up OpenAI API
        self.api_key = os.getenv('OPENAI_API_KEY')
        if not self.api_key:
            raise ValueError("OpenAI API key is required. Set OPENAI_API_KEY environment variable.")

        self.model_name = os.getenv('OPENAI_MODEL', DEFAULT_MODEL_NAME)
        self.max_tokens = int(os.getenv('OPENAI_MAX_TOKENS', DEFAULT_MAX_TOKENS))
        self.temperature = float(os.getenv('OPENAI_TEMPERATURE', DEFAULT_TEMPERATURE))
        self.max_retries = int(os.getenv('OPENAI_MAX_RETRIES', DEFAULT_MAX_RETRIES))
        self.timeout_seconds = int(os.getenv('OPENAI_TIMEOUT_SECONDS', DEFAULT_TIMEOUT_SECONDS))

        # Initialize OpenAI client with custom HTTP client for better timeout handling
        self.client = OpenAI(
            api_key=self.api_key,
            http_client=httpx.Client(
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
            )
        )
        self.call_meta = self.redis.get_call_meta()
        if not self.call_meta:
            self.call_meta = self.redis.create_call_meta()
        self.business_type = self.call_meta['business']['business_type']
        if self.business_type == "general":
            self.enriched_functions = self.load_enriched_functions('prompt_general_functions.json')
            self.functions = self.extract_openai_function_fields()
            self.prompt_class = GeneralPrompt(call_sid, self.call_meta, self.enriched_functions)
        elif self.business_type == "restaurant":
            pass
            # self.enriched_functions = self.load_enriched_functions('prompt_restaurant_functions.json')
            # self.functions = self.extract_openai_function_fields()
            # self.prompt_class = RestaurantPrompt(call_sid, self.call_meta, self.enriched_functions)

        self.call_messages = self.redis.get_call_conversation()
        if not self.call_messages:
            self.enriched_functions = self.load_enriched_functions('prompt_restaurant_functions.json')
            self.functions = self.extract_openai_function_fields()
            self.prompt_class = RestaurantPrompt(call_sid, self.call_meta, self.enriched_functions)
            self.system_prompt = self.prompt_class.prepare_system_prompt()
            self.hints = self.prompt_class.prepare_hints()

            self.redis.update_system_prompt(self.system_prompt)
            self.call_messages = self.redis.get_call_conversation()

            self.redis.set_value(f"{self.call_sid}-system_prompt", self.system_prompt, ex=21600)
            self.redis.set_value(f"{self.call_sid}-enriched_functions", self.enriched_functions, ex=21600)
            self.redis.set_value(f"{self.call_sid}-functions", self.functions, ex=21600)
            self.redis.set_value(f"{self.call_sid}-hints", self.functions, ex=21600)
        else:
            self.system_prompt = self.redis.get_value(f"{self.call_sid}-system_prompt")
            self.functions = self.redis.get_value(f"{self.call_sid}-functions")
            self.enriched_functions = self.redis.get_value(f"{self.call_sid}-enriched_functions")
            self.hints = self.redis.get_value(f"{self.call_sid}-hints")
            pass

    async def initialize(self):
        """
        Initialize the ConversationManager by fetching MCP tools.
        Call this once after creating the instance.
        """
        logger.info(f"Initializing ConversationManager for call {self.call_sid}")

        # Fetch MCP tools once
        self.mcp_tools = await self._get_mcp_tools()

        if not self.mcp_tools:
            logger.warning("No MCP tools loaded - AI will have no tools available")
        else:
            logger.info(f"Loaded {len(self.mcp_tools)} MCP tools: {[t['function']['name'] for t in self.mcp_tools]}")

        return self

    async def initialize_mcp(self):
        """
        Initialize MCP client session using remote SSE server.

        Connects to: https://mcp.polydial.com/mcp
        """
        try:
            logger.info(f"Initializing MCP session for call {self.call_sid}")

            # Create SSE client connection
            async with sse_client(
                    url="https://mcp.polydial.com/mcp"
            ) as (read, write):
                # Store the transport streams
                self.mcp_transport = (read, write)

                # Create MCP session
                self.mcp_session = ClientSession(read, write)

                # Initialize the session
                await self.mcp_session.initialize()

                logger.info("MCP session initialized successfully")

        except Exception as e:
            logger.error(f"Error initializing MCP session: {str(e)}")
            raise

    async def cleanup(self):
        """
        Cleanup MCP session when call ends.
        """
        try:
            if self.mcp_session:
                logger.info(f"Cleaning up MCP session for call {self.call_sid}")
                # Close the session gracefully
                await self.mcp_session.__aexit__(None, None, None)
                self.mcp_session = None
                self.mcp_transport = None

        except Exception as e:
            logger.error(f"Error cleaning up MCP session: {str(e)}")

    def get_conversation_voice(self):
        self.call_meta = self.redis.get_call_meta()
        result={
            'voice_language' : self.call_meta['voice']['voice_language'],
            'voice_name' : self.call_meta['voice']['voice_name']
        }
        return result



    @log_execution_time
    def load_enriched_functions(self, file_name) -> list:
        """Load function definitions from JSON config file and return only OpenAI-compliant fields."""
        try:
            config_path = os.path.join(os.path.dirname(__file__), file_name)
            with open(config_path, 'r', encoding='utf-8') as f:
                enriched_functions = json.load(f)
        except FileNotFoundError:
            logger.warning("Functions configuration file not found. Function calling will be disabled.")
            return []
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in functions configuration: {e}")
            return []
        return enriched_functions

    @log_execution_time
    def extract_openai_function_fields(self) -> list:
        """Load function definitions from JSON config file and return only OpenAI-compliant fields."""
        cleaned_functions = []
        for func in self.enriched_functions:
            cleaned_func = {
                "name": func.get("name", ""),
                "description": func.get("description", ""),
                "parameters": {
                    "type": func.get("parameters", {}).get("type", "object"),
                    "properties": {},
                }
            }
            # Copy 'required' if present
            if "required" in func.get("parameters", {}):
                cleaned_func["parameters"]["required"] = func["parameters"]["required"]

            # Keep only valid JSON Schema keys inside each property
            valid_property_keys = {
                "type", "description", "enum", "minimum", "maximum", "format", "pattern", "items"
            }
            props = func.get("parameters", {}).get("properties", {})
            for prop_name, prop_attrs in props.items():
                cleaned_props = {k: v for k, v in prop_attrs.items() if k in valid_property_keys}
                cleaned_func["parameters"]["properties"][prop_name] = cleaned_props

            cleaned_functions.append(cleaned_func)

        return cleaned_functions

    @log_execution_time
    def initiate_system_prompt(self):
        """Initialize the system prompt in the conversation history if it doesn't exist."""
        messages = self.redis.get_call_conversation()
        if not messages:
            try:
                self.redis.add_call_conversation(
                    role="system", 
                    content=self.system_prompt
                )
                return True
            except FileNotFoundError:
                logger.error("System prompt file not found. Using default prompt.")
                default_prompt = "You are a helpful assistant."
                self.redis.add_call_conversation(
                    role="system", 
                    content=default_prompt
                )
            except Exception as e:
                logger.error(f"Error initializing system prompt: {str(e)}")
                raise
        return messages

    @log_execution_time
    def add_call_conversation(self, call_sid: str, role: str, content: str,
                           function_name: Optional[str] = None,
                           function_payload: Optional[Dict] = None) -> Dict:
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
        url = f"{self.base_url}/api/call-conversation/add"
        if function_name is None:
            payload = {
                "call_sid": call_sid,
                "role": role,
                "content": content
            }
        else:
            if role == "assistant":
                payload = {
                    "call_sid": call_sid,
                    "role": role,
                    "content": None,
                    "function_call": {
                        "name": function_name,
                        "arguments": function_payload
                    }
                }
            elif role == "function":
                 payload = {
                    "call_sid": call_sid,
                    "role": role,
                    "name": function_name,
                    "content": content
                }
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
        url = f"{API_BASE_URL}/api/call-conversation/list"
        payload = {
            "call_sid": self.call_sid
        }
        response = requests.post(url, json=payload, headers=self.headers)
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

    @log_execution_time
    async def get_ai_response(self):
        """
        Get a response from the AI based on the current conversation history.
        
        Returns:
            Dict containing the AI's response and role
        """
        self.call_messages = self.redis.get_call_conversation()
        
        if not self.call_messages:
            return {"role": "assistant", "content": "I'm sorry, I couldn't retrieve the conversation history."}
            
        try:
            mcp_tools = await self._get_mcp_tools()
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=self.call_messages,
                tools=mcp_tools,  # ← Changed from 'functions' to 'tools'
                tool_choice="auto",  # ← Changed from 'function_call' to 'tool_choice'
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                timeout=self.timeout_seconds
            )
            
            result = response.choices[0].message.content or ""
            
            # Check if function was called
            if response.choices[0].finish_reason == "tool_calls":
                tool_calls = response.choices[0].message.tool_calls  # ← Now it's a list

                # Process all tool calls (can be multiple)
                tool_results = []
                for tool_call in tool_calls:
                    # Add the assistant's response (function call) to the conversation
                    self.redis.add_call_conversation(
                        role="assistant",
                        content=result,
                        tool_call_id=tool_call.id,  # ← New: tool call ID
                        tool_name=tool_call.function.name,
                        tool_arguments=tool_call.function.arguments
                    )
                    # Execute the MCP tool call
                    tool_result = await self._execute_mcp_tool(
                        tool_name=tool_call.function.name,
                        tool_arguments=tool_call.function.arguments,
                        tool_call_id=tool_call.id
                    )

                    tool_results.append(tool_result)
                result = "\n".join(tool_results)
                role = "tool"  # ← Changed from "function" to "tool"
            else:
                # Add assistant's regular response to the conversation
                self.redis.add_call_conversation(
                    role="assistant",
                    content=result
                )
                role = "assistant"
            return {"role": role, "content": result}
            
        except Exception as e:
            logger.error(f"Error getting AI response: {str(e)}")
            return {"role": "assistant", "content": "I'm sorry, I encountered an error processing your request."}

    async def _get_mcp_tools(self) -> list:
        """
        Fetch MCP tools using HTTP transport (streamable-http).
        """
        logger.info(f"=" * 60)
        logger.info(f"FETCHING MCP TOOLS")
        logger.info(f"=" * 60)
        logger.info(f"MCP URL: {self.mcp_url}")

        try:
            async with httpx.AsyncClient(timeout=30.0) as http_client:
                # Build the full URL
                list_tools_url = f"{self.mcp_url}/list_tools"
                logger.info(f"Full endpoint URL: {list_tools_url}")

                # Make the request
                logger.info(f"Sending POST request to {list_tools_url}")
                response = await http_client.post(list_tools_url, json={})

                # Log response details
                logger.info(f"Response status code: {response.status_code}")
                logger.info(f"Response headers: {dict(response.headers)}")
                logger.info(f"Response content-type: {response.headers.get('content-type')}")

                # Log raw response
                raw_text = response.text
                logger.info(f"Raw response text (first 500 chars): {raw_text[:500]}")

                if response.status_code != 200:
                    logger.error(f"❌ HTTP error {response.status_code}")
                    logger.error(f"Response body: {raw_text}")
                    return []

                # Try to parse JSON
                logger.info("Attempting to parse JSON response...")
                try:
                    result = response.json()
                    logger.info(f"✅ JSON parsed successfully")
                    logger.info(f"Response keys: {list(result.keys())}")
                    logger.info(f"Full parsed response: {json.dumps(result, indent=2)}")
                except json.JSONDecodeError as e:
                    logger.error(f"❌ JSON decode error: {str(e)}")
                    logger.error(f"Raw response was: {raw_text}")
                    return []

                # Extract tools
                logger.info("Extracting 'tools' from response...")
                tools = result.get('tools', [])
                logger.info(f"Tools type: {type(tools)}")
                logger.info(f"Number of tools: {len(tools)}")

                if not tools:
                    logger.warning("⚠️ 'tools' key is empty or missing!")
                    logger.warning(f"Available keys in response: {list(result.keys())}")
                    logger.warning(f"Full response: {result}")
                    return []

                logger.info(f"✅ Found {len(tools)} tools in response")

                # Log each tool
                for idx, tool in enumerate(tools):
                    logger.info(f"\nTool #{idx + 1}:")
                    logger.info(f"  Type: {type(tool)}")
                    logger.info(f"  Content: {tool}")
                    if isinstance(tool, dict):
                        logger.info(f"  Keys: {list(tool.keys())}")
                        logger.info(f"  Name: {tool.get('name', 'NO NAME')}")
                        logger.info(f"  Description: {tool.get('description', 'NO DESC')}")

                # Convert to OpenAI format
                logger.info("\nConverting to OpenAI tool format...")
                openai_tools = []

                for idx, tool in enumerate(tools):
                    try:
                        openai_tool = {
                            "type": "function",
                            "function": {
                                "name": tool.get('name'),
                                "description": tool.get('description', ''),
                                "parameters": tool.get('inputSchema', {})
                            }
                        }
                        openai_tools.append(openai_tool)
                        logger.info(f"  ✅ Converted tool #{idx + 1}: {tool.get('name')}")
                    except Exception as e:
                        logger.error(f"  ❌ Error converting tool #{idx + 1}: {str(e)}")

                logger.info(f"\n{'=' * 60}")
                logger.info(f"SUMMARY: Returning {len(openai_tools)} tools")
                logger.info(f"{'=' * 60}\n")

                return openai_tools

        except httpx.ConnectError as e:
            logger.error(f"❌ Connection error: Cannot reach {self.mcp_url}")
            logger.error(f"Error: {str(e)}")
            logger.error("Is the MCP server running?")
            return []
        except httpx.TimeoutException as e:
            logger.error(f"❌ Timeout error: Server at {self.mcp_url} took too long to respond")
            logger.error(f"Error: {str(e)}")
            return []
        except Exception as e:
            logger.error(f"❌ Unexpected error fetching MCP tools: {str(e)}")
            logger.error(f"Error type: {type(e).__name__}")
            import traceback
            logger.error(f"Traceback:\n{traceback.format_exc()}")
            return []

    async def _execute_mcp_tool(self, tool_name: str, tool_arguments: str, tool_call_id: str) -> str:
        try:
            args = json.loads(tool_arguments)

            # NEW: HTTP POST request
            async with httpx.AsyncClient(timeout=30.0) as http_client:

                # NEW: POST to /call_tool endpoint
                response = await http_client.post(
                    f"{self.mcp_url}/call_tool",  # ← NEW endpoint
                    json={
                        "name": tool_name,
                        "arguments": args
                    }
                )

                # NEW: Check HTTP status
                if response.status_code != 200:
                    error_msg = f"Tool call failed: {response.status_code}"
                    logger.error(error_msg)
                    return error_msg

                # NEW: Parse JSON response
                result = response.json()
                content = result.get('content', [])

                # NEW: Extract content from dict/list structure
                if isinstance(content, list):
                    content_parts = []
                    for block in content:
                        if isinstance(block, dict):
                            if 'text' in block:
                                content_parts.append(block['text'])
                            else:
                                content_parts.append(json.dumps(block))
                        else:
                            content_parts.append(str(block))

                    tool_result = "\n".join(content_parts) if content_parts else json.dumps(result)
                else:
                    tool_result = str(content)

                # Add to conversation
                self.redis.add_call_conversation(
                    role="tool",
                    content=tool_result,
                    tool_call_id=tool_call_id,
                    tool_name=tool_name
                )

                return tool_result

        except Exception as e:
            error_msg = f"Error executing tool {tool_name}: {str(e)}"
            logger.error(error_msg)
            return error_msg

    def update_customer_language(self, language: str) -> str:
        """
        Update the customer's preferred language.
        
        Args:
            language: The new language code (e.g., 'en', 'es', 'fr')
            
        Returns:
            str: Status message indicating success or failure
        """
        try:
            customer_id = self.call_meta['customer'].get('customer_id')
            if not customer_id:
                logger.error("No customer ID found in call metadata")
                return "Error: No customer information available"
                
            url = f"{self.redis.base_url}/api/customers"
            payload = {
                "customer_id": customer_id,
                "language": language
            }
            
            response = requests.put(url, json=payload, headers=self.redis.headers)
            response.raise_for_status()
            res = response.json()

            if res.get('success'):
                # Update the local call metadata
                self.call_meta['customer']['language'] = language
                
                # Update the prompt with the new language
                self.prompt_class.set_call_meta(self.call_meta)
                new_prompt = self.prompt_class.prepare_system_prompt()
                self.redis.update_system_prompt(new_prompt)
                
                return "Customer language updated successfully"
                
            logger.error(f"Failed to update customer language: {res.get('error', 'Unknown error')}")
            return "An error occurred while updating customer information"
            
        except requests.exceptions.RequestException as e:
            logger.error(f"API request failed: {str(e)}")
            return f"Error: Failed to update customer language - {str(e)}"
        except Exception as e:
            logger.error(f"Unexpected error in update_customer_language: {str(e)}")
            return "An unexpected error occurred while updating the language"

    def process_user_input(self, user_input: str, source="voice") -> Dict:
        """
        Process user input, detect language, and return the AI's response.
        
        Args:
            user_input: The user's input message
            
        Returns:
            Dict containing the AI's response and role
        """
        if source == "text":
            # Detect language and update if necessary
            langid.set_languages(self.supported_languages)
            language, confidence = langid.classify(user_input)

            if self.call_meta['customer'].get('language') != language:
                if language in self.supported_languages:
                    self.update_customer_language(language)
                    self.call_meta['customer']['language'] = language
                    self.prompt_class.set_call_meta(self.call_meta)
                    prompt = self.prompt_class.prepare_system_prompt()
                    self.redis.update_system_prompt(prompt)
        
        # Add user message to conversation
        self.redis.add_call_conversation(role="user", content=user_input)
        ai_resp = self.get_ai_response()
        # Get AI response
        return ai_resp

    async def handle_user_input(self, user_input: str) -> str:
        """
        Handle user input and return the appropriate response.
        
        Args:
            user_input: The user's input message
            
        Returns:
            str: The response to send back to the user
        """
        ai_response = await self.process_user_input(user_input)
        
        if ai_response['role'] == "assistant":
            return ai_response['content']
            
        elif ai_response['role'] == "function":
            # Add function result to conversation
            self.redis.add_call_conversation(
                role="assistant",
                content=ai_response['content']
            )
            
            # Handle special function results
            if ai_response["content"] == 'hangup':
                return "Hangup"
            # elif ai_response['content'] == "update_customer_language":
            #     return "update_customer_language"
            #
            # Get a follow-up response from the AI
            response = await self.get_ai_response()
            return response.get("content", "I'm sorry, I couldn't process your request.")

    def sync_redis_with_db(self, timestamp, call_status="default", duration=-1, direction="inbound"):
        redis_call_manager = RedisCallManager(self.call_sid)
        self.call_meta['call_duration'] = duration
        self.call_meta['call_status'] = call_status
        self.call_meta['call_start'] = utils.convert_datetime(timestamp, "America/Toronto")
        self.call_meta['call_end'] = utils.convert_datetime(timestamp, "America/Toronto")
        self.call_meta['direction'] = direction
        self.save_call_meta_to_db(self.call_sid,self.call_meta)
        redis_call_manager.delete_call_meta()
        self.save_conversation_to_db(self.call_sid,self.call_messages)
        redis_call_manager.delete_call_conversation()

    @log_execution_time
    def save_call_meta_to_db(self, call_sid, meta):
        request_body = {
            "call_sid": call_sid,
            "meta": meta,
            "business_id": meta['business']['business_id'],
            "customer_id": meta['customer']['customer_id'],
            "call_duration": meta['call_duration'],
            "call_status": meta['call_status'],
            "call_start": meta['call_start'],
            "call_end": meta['call_end']
        }
        url = f"{API_BASE_URL}/api/call-meta/create"
        try:
            response = requests.post(url, json=request_body, headers=self.headers)
            response.raise_for_status()
            logger.info(f"✅ Call meta saved successfully for {call_sid}")
            return True
        except requests.exceptions.HTTPError as http_err:
            logger.error(f"❌ HTTP error saving call meta for {call_sid}: {http_err} | Response: {response.text}")
        except requests.exceptions.RequestException as req_err:
            logger.error(f"❌ Request error saving call meta for {call_sid}: {req_err}")
        return False

    def save_conversation_to_db(self, call_sid, messages):
        request_body = {
            "call_sid": call_sid,
            "messages": messages
        }
        url = f"{API_BASE_URL}/api/call-conversation/save-bulk-messages"
        try:
            response = requests.post(url, json=request_body, headers=self.headers, timeout=10)
            response.raise_for_status()
            logger.info(f"✅ Conversation saved successfully for {call_sid}")
            return True
        except requests.exceptions.HTTPError as http_err:
            logger.error(f"❌ HTTP error saving conversation for {call_sid}: {http_err} | Response: {response.text}")
        except requests.exceptions.RequestException as req_err:
            logger.error(f"❌ Request error saving conversation for {call_sid}: {req_err}")
        return False