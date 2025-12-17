"""
Multi-Provider AI Client
Supports: OpenAI, Gemini, Claude (Anthropic), DeepSeek
Controlled by AI_MODEL environment variable
"""

import os
import json
import logging
from typing import Dict, List, Any, Optional
from dotenv import load_dotenv
# import google.generativeai as genai
# from google.generativeai.types import HarmCategory, HarmBlockThreshold
import httpx
from google import genai
from google.genai import types

load_dotenv()
logger = logging.getLogger(__name__)


class MultiProviderAIClient:
    """
    Unified AI client that routes requests to different providers
    based on AI_MODEL environment variable.

    Supported providers:
    - openai (default)
    - gemini
    - claude
    - deepseek
    """

    def __init__(self, call_sid, business_phone, customer_phone, redis, system_prompt="", mcp_tools=None, mcp_session_id=None ):
        self.provider = os.getenv('AI_MODEL', 'openai')
        self.mcp_url = "https://mcp.polydial.com/mcp"
        self.call_sid=call_sid
        self.business_phone=business_phone
        self.customer_phone=customer_phone
        self.client = None
        self.redis = redis
        self.mcp_session_id=mcp_session_id
        self.mcp_tools = mcp_tools
        self.gemini_mcp_tool = None
        self.gemini_available_tools = None
        self.chat = None
        self.system_prompt = system_prompt
        self._initialize_client()
        logger.info(f"🤖 Initialized AI client with provider: {self.provider}")

    def _initialize_client(self):
        """Initialize the appropriate AI client based on provider"""
        if self.provider == 'openai':
            self._init_openai()
        elif self.provider == 'gemini':
            self._init_gemini()
        elif self.provider == 'claude':
            self._init_claude()
        elif self.provider == 'deepseek':
            self._init_deepseek()
        else:
            logger.warning(f"⚠️ Unknown provider '{self.provider}', falling back to OpenAI")
            self.provider = 'openai'
            self._init_openai()

    def _init_openai(self):
        """Initialize OpenAI client"""
        try:
            from openai import OpenAI
            api_key = os.getenv('OPENAI_API_KEY')
            if not api_key:
                raise ValueError("OPENAI_API_KEY not found in environment")
            self.client = OpenAI(api_key=api_key)
            logger.info("✅ OpenAI client initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize OpenAI: {e}")
            raise

    async def execute_gemini_mcp_tool(self, tool_name: str, arguments: dict = None) -> str:
        """
        Generic method registered with Gemini. It executes any known MCP tool
        using the correct JSON-RPC 'tools/call' structure.
        """
        if not self.mcp_session_id:
            return json.dumps({"error": "MCP session not initialized. Cannot execute tool."})

        if tool_name not in json.dumps(self.mcp_tools):
            # Fallback to a dictionary for arguments if None was passed by Gemini
            arguments = arguments if arguments is not None else {}
            return json.dumps({"error": f"Tool '{tool_name}' not found in MCP tool list"})

        logger.info(f"[MCP EXEC] --> Executing tool: {tool_name} with args: {arguments}")

        headers = {"Accept": "application/json", "Content-Type": "application/json",
                   "mcp-session-id": self.mcp_session_id}

        # *** CRITICAL FIX: STRUCTURE THE PAYLOAD FOR JSON-RPC 'tools/call' ***
        payload = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",  # <--- Use the standard execution method name
            "params": {
                "name": tool_name,  # <--- Pass the actual tool name here
                "arguments": arguments  # <--- Pass the arguments here
            }
        }
        # *************************************************************************

        try:
            async with httpx.AsyncClient(timeout=10.0) as http_client:
                response = await http_client.post(self.mcp_url, json=payload, headers=headers)

                if response.status_code != 200:
                    return json.dumps({"error": f"MCP tool execution failed with status {response.status_code}",
                                       "detail": response.text})

                result = response.json()

                if 'error' in result:
                    # Log the full error from the server for better debugging
                    logger.error(f"[MCP EXEC] Tool execution returned error: {result.get('error')}")
                    return json.dumps({"tool_error": result['error']})

                # Return the result object as a JSON string for Gemini
                return json.dumps(result.get('result'))

        except Exception as e:
            return json.dumps({"network_error": str(e)})

    def _init_gemini(self):
        """Initialize Google Gemini client"""
        try:
            model = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
            self.gemini_available_tools = {
                'execute_mcp_tool': self._execute_mcp_tool
            }

            self.gemini_mcp_tool = types.Tool(
                function_declarations=[
                    # Register the generic executor function
                    types.FunctionDeclaration(
                        name='execute_mcp_tool',
                        description="Executes any available Model Context Protocol (MCP) tool using its name and arguments. Available tools are listed in the prompt.",
                        parameters=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "tool_name": types.Schema(
                                    type=types.Type.STRING,
                                    description="The name of the MCP tool to execute (e.g., 'get_current_weather', 'get_profile')."
                                ),
                                "arguments": types.Schema(
                                    type=types.Type.OBJECT,
                                    description="A JSON object containing the arguments required by the MCP tool."
                                ),
                            },
                            required=["tool_name", "arguments"]
                        )
                    )
                ]
            )
            self.client = genai.Client()
            config = types.GenerateContentConfig(
                system_instruction=self.system_prompt,
                tools=[self.gemini_mcp_tool]  # Register the single generic tool
            )
            self.chat = self.client.chats.create(model=model, config=config)
            logger.info(f"✅ Gemini client initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize Gemini: {e}")
            raise

    def _init_claude(self):
        """Initialize Anthropic Claude client"""
        try:
            from anthropic import Anthropic
            api_key = os.getenv('ANTHROPIC_API_KEY') or os.getenv('CLAUDE_API_KEY')
            if not api_key:
                raise ValueError("ANTHROPIC_API_KEY or CLAUDE_API_KEY not found in environment")
            self.client = Anthropic(api_key=api_key)
            logger.info("✅ Claude client initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize Claude: {e}")
            raise

    def _init_deepseek(self):
        """Initialize DeepSeek client (uses OpenAI-compatible API)"""
        try:
            from openai import OpenAI
            api_key = os.getenv('DEEPSEEK_API_KEY')
            base_url = os.getenv('DEEPSEEK_BASE_URL', 'https://api.deepseek.com/v1')
            if not api_key:
                raise ValueError("DEEPSEEK_API_KEY not found in environment")
            self.client = OpenAI(api_key=api_key, base_url=base_url)
            logger.info("✅ DeepSeek client initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize DeepSeek: {e}")
            raise

    def _get_default_temperature(self) -> float:
        """Get default temperature for current provider"""
        temp_map = {
            'openai': os.getenv('OPENAI_DEFAULT_TEMPERATURE', '0.7'),
            'gemini': os.getenv('GEMINI_DEFAULT_TEMPERATURE', '0.7'),
            'claude': os.getenv('CLAUDE_DEFAULT_TEMPERATURE', '0.7'),
            'deepseek': os.getenv('DEEPSEEK_DEFAULT_TEMPERATURE', '0.7')
        }
        return float(temp_map.get(self.provider, '0.7'))

    def _get_default_max_tokens(self) -> int:
        """Get default max_tokens for current provider"""
        tokens_map = {
            'openai': os.getenv('OPENAI_DEFAULT_MAX_TOKENS', '16384'),
            'gemini': os.getenv('GEMINI_DEFAULT_MAX_TOKENS', '8192'),
            'claude': os.getenv('CLAUDE_DEFAULT_MAX_TOKENS', '16384'),
            'deepseek': os.getenv('DEEPSEEK_DEFAULT_MAX_TOKENS', '8192')
        }
        return int(tokens_map.get(self.provider, '4096'))

    async def get_completion(
            self,
            messages: List[Dict[str, str]],
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            tools: Optional[List[Dict]] = None,
            tool_choice: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Get completion from the configured AI provider.

        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature (None = use provider default from .env)
            max_tokens: Maximum tokens in response (None = use provider default from .env)
            tools: Optional list of tool/function definitions
            tool_choice: Optional tool choice strategy

        Returns:
            Dict with 'content', 'role', and optionally 'tool_calls'
        """
        # Use provider-specific defaults if not specified
        if temperature is None:
            temperature = self._get_default_temperature()
        if max_tokens is None:
            max_tokens = self._get_default_max_tokens()

        try:
            if self.provider == 'openai':
                # This is an async function, so we await it
                return await self._get_openai_completion(messages, temperature, max_tokens, tools, tool_choice)

            elif self.provider == 'gemini':
                # FIX: Use asyncio.to_thread to run the synchronous _get_gemini_completion
                # on a separate thread, preventing the main event loop from blocking.
                # import asyncio
                # return await asyncio.to_thread(
                #     self._get_gemini_completion,
                #     messages,
                #     temperature,
                #     max_tokens,
                #     tools
                #     # Note: tool_choice is not passed to _get_gemini_completion based on its signature
                # )
                return await self._get_gemini_completion(messages, temperature, max_tokens, tools)
            elif self.provider == 'claude':
                # This is an async function, so we await it
                return await self._get_claude_completion(messages, temperature, max_tokens, tools, tool_choice)

            elif self.provider == 'deepseek':
                # This is an async function, so we await it
                return await self._get_deepseek_completion(messages, temperature, max_tokens, tools, tool_choice)

            else:
                raise ValueError(f"Unknown provider: {self.provider}")

        except Exception as e:
            logger.error(f"❌ Error getting completion from {self.provider}: {e}", exc_info=True)
            # Note: If you want to show the specific error from the thread to the caller, keep the raise:
            raise

    async def _get_openai_completion(self, messages, temperature, max_tokens, tools, tool_choice):
        """Get completion from OpenAI"""
        model = os.getenv('OPENAI_MODEL', 'gpt-4o')

        kwargs = {
            'model': model,
            'messages': messages,
            'temperature': temperature,
            'max_tokens': max_tokens
        }

        if tools:
            kwargs['tools'] = tools
            if tool_choice:
                kwargs['tool_choice'] = tool_choice

        response = self.client.chat.completions.create(**kwargs)
        message = response.choices[0].message

        result = {
            'role': message.role,
            'content': message.content or ''
        }

        if hasattr(message, 'tool_calls') and message.tool_calls:
            result['tool_calls'] = [
                {
                    'id': tc.id,
                    'type': tc.type,
                    'function': {
                        'name': tc.function.name,
                        'arguments': tc.function.arguments
                    }
                }
                for tc in message.tool_calls
            ]

        return result

    import os
    import json
    import logging  # Assuming you have a logger instance defined as 'logger'

    # Get logger instance
    logger = logging.getLogger(__name__)

    # Removed 'async' to match synchronous API calls
    async def _get_gemini_completion(self, messages, temperature, max_tokens, tools):
        """Get completion from Google Gemini (supports function calling/tool use)"""
        user_input = messages[-1]

        response = self.chat.send_message(user_input['content'])
        can_take_user_input = True
        # --- Tool Calling Logic ---
        while response.function_calls:
            logger.info("[AGENT] --> Gemini requested a function call. Executing tool...")

            function_responses_parts = []

            # Execute ALL requested calls
            for func_call in response.function_calls:
                function_name = func_call.name
                tool_arguments = dict(func_call.args)
                tool_name= tool_arguments['tool_name']
                tool_function = self.gemini_available_tools.get(function_name)
                tool_call_id = "dummy"
                if tool_function:
                    # CRITICAL: Call the executor to get the raw JSON result
                    tool_result = await self._execute_mcp_tool(
                        tool_name=tool_name,
                        tool_arguments=tool_arguments['arguments'],
                        tool_call_id=tool_call_id
                    )

                    logger.info(f"   - Tool result received for {function_name}. Preparing response part.")

                    # CRITICAL FIX: Package the raw tool_result JSON STRING
                    # into a Part object to send back to the model.
                    function_responses_parts.append(
                        types.Part.from_function_response(
                            name=function_name,
                            response={'content': tool_result}
                        )
                    )
                else:
                    logger.error(f"[AGENT] ERROR: Unknown function: {function_name}")
                    function_responses_parts.append(
                        types.Part.from_function_response(
                            name=function_name,
                            response={'content': json.dumps({"error": f"Tool '{function_name}' not available."})}
                        )
                    )

            # 3. Send the Tool Results Back to Gemini (Second Call)
            # The model uses this data to generate the final human-readable response.
            logger.info("[AGENT] --> Sending tool results back to Gemini for final answer...")

            # FIX 1: Remove 'contents=' (as per previous error resolution)
            # FIX 2: This new response will either contain final text or another function_call
            response = self.chat.send_message(function_responses_parts)

        # --- Final Response ---
        final_text = response.text

        if final_text is None or final_text.strip() == "":
            # Fallback for empty text responses (e.g., if tool call failed or model filtered output)
            logger.warning("🤖 Received an empty text response. Check model filters or tool execution logic.")
            print("\n🤖 Bot: Retry")
            can_take_user_input = False
        else:
            # 4. Display the FINAL human-readable text
            print(f"\n🤖 Bot: {final_text}\n")
        result = {
            'content': final_text
        }
        return result

    async def _get_claude_completion(self, messages, temperature, max_tokens, tools, tool_choice):
        """Get completion from Anthropic Claude"""
        model = os.getenv('CLAUDE_MODEL', 'claude-3-5-sonnet-20241022')

        # Extract system message and convert messages to Claude format
        system_message = None
        claude_messages = []

        i = 0
        while i < len(messages):
            msg = messages[i]

            if msg['role'] == 'system':
                system_message = msg['content']
                i += 1
                continue

            # Handle tool role - Claude uses user messages with tool_result content
            if msg['role'] == 'tool':
                # Find the assistant message with tool_use that this responds to
                # Claude expects: assistant (with tool_use) -> user (with tool_result)
                tool_result_content = []

                # Collect all consecutive tool messages
                while i < len(messages) and messages[i]['role'] == 'tool':
                    tool_msg = messages[i]
                    tool_result_content.append({
                        'type': 'tool_result',
                        'tool_use_id': tool_msg.get('tool_call_id', ''),
                        'content': tool_msg['content']
                    })
                    i += 1

                # Add as user message with tool_result content
                claude_messages.append({
                    'role': 'user',
                    'content': tool_result_content
                })
                continue

            # Handle assistant messages with tool calls
            if msg['role'] == 'assistant' and 'tool_calls' in msg:
                # Convert to Claude's tool_use format
                content = []

                # Add text content if present
                if msg.get('content'):
                    content.append({
                        'type': 'text',
                        'text': msg['content']
                    })

                # Add tool_use blocks
                for tc in msg['tool_calls']:
                    # Parse arguments
                    args = tc['function']['arguments']
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except:
                            args = {}

                    content.append({
                        'type': 'tool_use',
                        'id': tc['id'],
                        'name': tc['function']['name'],
                        'input': args
                    })

                claude_messages.append({
                    'role': 'assistant',
                    'content': content
                })
                i += 1
                continue

            # Regular message
            claude_messages.append({
                'role': msg['role'],
                'content': msg['content']
            })
            i += 1

        kwargs = {
            'model': model,
            'messages': claude_messages,
            'temperature': temperature,
            'max_tokens': max_tokens
        }

        if system_message:
            kwargs['system'] = system_message

        if tools:
            # Convert OpenAI tool format to Claude format
            claude_tools = []
            for tool in tools:
                if tool['type'] == 'function':
                    claude_tools.append({
                        'name': tool['function']['name'],
                        'description': tool['function'].get('description', ''),
                        'input_schema': tool['function'].get('parameters', {})
                    })
            kwargs['tools'] = claude_tools

            if tool_choice and tool_choice != 'auto':
                kwargs['tool_choice'] = {'type': tool_choice}

        response = self.client.messages.create(**kwargs)

        result = {
            'role': 'assistant',
            'content': ''
        }

        # Extract text and tool calls from response
        for block in response.content:
            if block.type == 'text':
                result['content'] += block.text
            elif block.type == 'tool_use':
                if 'tool_calls' not in result:
                    result['tool_calls'] = []

                # Ensure arguments are properly JSON-encoded
                args_input = block.input
                if isinstance(args_input, dict):
                    # Convert dict to JSON string
                    args_str = json.dumps(args_input)
                elif isinstance(args_input, str):
                    # Already a string, use as-is
                    args_str = args_input
                else:
                    # Fallback - convert to JSON
                    args_str = json.dumps(args_input)

                result['tool_calls'].append({
                    'id': block.id,
                    'type': 'function',
                    'function': {
                        'name': block.name,
                        'arguments': args_str
                    }
                })

        return result

    async def _get_deepseek_completion(self, messages, temperature, max_tokens, tools, tool_choice):
        """Get completion from DeepSeek (OpenAI-compatible)"""
        model = os.getenv('DEEPSEEK_MODEL', 'deepseek-chat')

        kwargs = {
            'model': model,
            'messages': messages,
            'temperature': temperature,
            'max_tokens': max_tokens
        }

        if tools:
            kwargs['tools'] = tools
            if tool_choice:
                kwargs['tool_choice'] = tool_choice

        response = self.client.chat.completions.create(**kwargs)
        message = response.choices[0].message

        result = {
            'role': message.role,
            'content': message.content or ''
        }

        if hasattr(message, 'tool_calls') and message.tool_calls:
            result['tool_calls'] = [
                {
                    'id': tc.id,
                    'type': tc.type,
                    'function': {
                        'name': tc.function.name,
                        'arguments': tc.function.arguments
                    }
                }
                for tc in message.tool_calls
            ]

        return result

    async def _execute_mcp_tool(self, tool_name: str, tool_arguments: str, tool_call_id: str) -> str:
        """
        Execute an MCP tool using JSON-RPC over HTTP.
        """
        if not self.mcp_session_id:
            error_msg = "Cannot execute tool: MCP session not initialized"
            logger.error(error_msg)
            return error_msg

        try:
            args = tool_arguments
            args['order']['call_sid'] = self.call_sid
            args['order']['business_phone'] = self.business_phone
            args['order']['customer_phone'] = self.customer_phone

            logger.info(f"Executing MCP tool: {tool_name} with args: {args}")

            headers = {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "mcp-session-id": self.mcp_session_id  # ← Session ID in header
            }

            async with httpx.AsyncClient(timeout=30.0) as http_client:
                response = await http_client.post(
                    self.mcp_url,
                    json={
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": tool_name,
                            "arguments": args
                        }
                    },
                    headers=headers
                )

                if response.status_code != 200:
                    error_msg = f"Tool call failed: {response.status_code} - {response.text}"
                    logger.error(error_msg)

                    self.redis.add_call_conversation(
                        role="tool",
                        content=error_msg,
                        tool_call_id=tool_call_id,
                        tool_name=tool_name
                    )

                    return error_msg

                result = response.json()
                logger.info(f"Tool response: {result}")

                # Extract content from JSON-RPC response
                tool_result_data = result.get('result', {})
                content = tool_result_data.get('content', [])

                # Parse content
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

                    tool_result = "\n".join(content_parts) if content_parts else json.dumps(tool_result_data)
                else:
                    tool_result = str(content)

                logger.info(f"Tool {tool_name} result: {tool_result[:200]}...")

                # Add tool result to conversation
                self.redis.add_call_conversation(
                    role="tool",
                    content=tool_result,
                    tool_call_id=tool_call_id,
                    tool_name=tool_name
                )

                return tool_result

        except Exception as e:
            error_msg = f"Error executing tool {tool_name}: {str(e)}"
            logger.error(error_msg, exc_info=True)

            self.redis.add_call_conversation(
                role="tool",
                content=error_msg,
                tool_call_id=tool_call_id,
                tool_name=tool_name
            )

            return error_msg


# Global client instance (singleton pattern)
_ai_client_instance = None


def get_ai_client(call_sid, business_phone, customer_phone, redis, system_prompt="", mcp_tool=None, mcp_session_id=None) -> MultiProviderAIClient:
    """Get or create the global AI client instance"""
    global _ai_client_instance
    if _ai_client_instance is None:
        _ai_client_instance = MultiProviderAIClient(call_sid, business_phone, customer_phone, redis, system_prompt, mcp_tool, mcp_session_id)
    return _ai_client_instance


def reset_ai_client():
    """Reset the global AI client (useful for testing or switching providers)"""
    global _ai_client_instance
    _ai_client_instance = None