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

    def __init__(self):
        self.provider = os.getenv('AI_MODEL', 'openai').lower()
        self.client = None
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

    def _init_gemini(self):
        """Initialize Google Gemini client"""
        try:
            import google.generativeai as genai
            api_key = os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY')
            if not api_key:
                raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY not found in environment")
            genai.configure(api_key=api_key)
            # Store the genai module for later use
            self.client = genai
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
                return await self._get_openai_completion(messages, temperature, max_tokens, tools, tool_choice)
            elif self.provider == 'gemini':
                return await self._get_gemini_completion(messages, temperature, max_tokens, tools)
            elif self.provider == 'claude':
                return await self._get_claude_completion(messages, temperature, max_tokens, tools, tool_choice)
            elif self.provider == 'deepseek':
                return await self._get_deepseek_completion(messages, temperature, max_tokens, tools, tool_choice)
        except Exception as e:
            logger.error(f"❌ Error getting completion from {self.provider}: {e}", exc_info=True)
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

    async def _get_gemini_completion(self, messages, temperature, max_tokens, tools):
        """Get completion from Google Gemini (supports Gemini 2.0 function calling)"""
        import google.generativeai as genai
        from google.generativeai.types import HarmCategory, HarmBlockThreshold

        # Extract system instruction and convert messages
        system_instruction = None
        gemini_history = []
        last_user_message = None

        for msg in messages:
            if msg['role'] == 'system':
                system_instruction = msg['content']
            elif msg['role'] == 'user':
                # Store last user message separately
                last_user_message = msg['content']
            elif msg['role'] == 'assistant':
                # Add to history (but only if we have a user message before it)
                if last_user_message:
                    gemini_history.append({
                        'role': 'user',
                        'parts': [last_user_message]
                    })
                    gemini_history.append({
                        'role': 'model',
                        'parts': [msg['content'] or '']
                    })
                    last_user_message = None
            elif msg['role'] == 'tool':
                # Skip tool messages for now (would need special handling)
                continue

        # Configure generation with safety settings
        generation_config = genai.types.GenerationConfig(
            temperature=temperature,
            max_output_tokens=max_tokens,
        )

        # Relaxed safety settings to avoid blocking
        safety_settings = {
            HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
        }

        # Convert OpenAI-style tools to Gemini format
        gemini_tools = None
        if tools and len(tools) > 0:
            gemini_tools = self._convert_tools_to_gemini_format(tools)
            if gemini_tools:
                logger.info(f"🔧 Converted {len(tools)} tools for Gemini 2.0")
            else:
                logger.warning(f"⚠️ Failed to convert tools for Gemini, proceeding without tools")

        # Get model name
        model_name = os.getenv('GEMINI_MODEL', 'gemini-2.0-flash-exp')

        # Check if using Gemini 2.0 (better tool support)
        is_gemini_2 = '2.0' in model_name or '2-0' in model_name

        if not is_gemini_2 and gemini_tools:
            logger.warning("⚠️ Gemini 1.5 has limited tool support. For best results, use gemini-2.0-flash-exp")

        # Create model with system instruction and tools
        model_kwargs = {
            'model_name': model_name,
            'safety_settings': safety_settings
        }

        if system_instruction:
            model_kwargs['system_instruction'] = system_instruction

        if gemini_tools:
            model_kwargs['tools'] = gemini_tools

        model = genai.GenerativeModel(**model_kwargs)

        # Start chat with history
        chat = model.start_chat(history=gemini_history)

        # Send the last user message
        if not last_user_message:
            last_user_message = "Continue"

        try:
            # Get response
            response = chat.send_message(
                last_user_message,
                generation_config=generation_config
            )

            # Check for function calls (Gemini 2.0 feature)
            result = {
                'role': 'assistant',
                'content': ''
            }

            # Extract text content
            if hasattr(response, 'text'):
                result['content'] = response.text

            # Check for function calls in Gemini 2.0
            if hasattr(response, 'candidates') and len(response.candidates) > 0:
                candidate = response.candidates[0]
                if hasattr(candidate.content, 'parts'):
                    tool_calls = []
                    for part in candidate.content.parts:
                        if hasattr(part, 'function_call'):
                            # Gemini function call format
                            fc = part.function_call

                            # Convert args to dict, handle None case
                            if fc.args:
                                try:
                                    args_dict = dict(fc.args)
                                except Exception:
                                    args_dict = {}
                            else:
                                args_dict = {}

                            tool_calls.append({
                                'id': f"call_{fc.name}_{len(tool_calls)}",
                                'type': 'function',
                                'function': {
                                    'name': fc.name,
                                    'arguments': json.dumps(args_dict)
                                }
                            })

                    if tool_calls:
                        result['tool_calls'] = tool_calls
                        logger.info(f"🔧 Gemini requested {len(tool_calls)} tool call(s)")

            return result

        except Exception as e:
            # Handle blocked responses
            error_msg = str(e)
            if 'finish_reason: 12' in error_msg or 'StopCandidateException' in error_msg:
                logger.warning(f"⚠️ Gemini response blocked (safety filter or recitation)")
                return {
                    'role': 'assistant',
                    'content': "I apologize, but I need to rephrase my response. Could you please ask your question again?"
                }
            raise

    def _convert_tools_to_gemini_format(self, openai_tools):
        """Convert OpenAI tool format to Gemini function declarations"""
        try:
            import google.generativeai as genai

            gemini_functions = []

            for i, tool in enumerate(openai_tools):
                try:
                    if tool.get('type') == 'function':
                        func = tool.get('function', {})

                        # Clean parameters - remove fields Gemini doesn't support
                        parameters = func.get('parameters', {})
                        cleaned_params = self._clean_schema_for_gemini(parameters)

                        # Create Gemini function declaration
                        gemini_func = genai.protos.FunctionDeclaration(
                            name=func.get('name', ''),
                            description=func.get('description', ''),
                            parameters=cleaned_params
                        )
                        gemini_functions.append(gemini_func)

                except Exception as e:
                    logger.warning(f"⚠️ Failed to convert tool {i}: {func.get('name', 'unknown')}: {e}")
                    continue

            if gemini_functions:
                logger.info(f"✅ Successfully converted {len(gemini_functions)}/{len(openai_tools)} tools for Gemini")
                return [genai.protos.Tool(function_declarations=gemini_functions)]

            logger.warning(f"⚠️ No tools successfully converted from {len(openai_tools)} tools")
            return None

        except Exception as e:
            logger.error(f"❌ Error converting tools to Gemini format: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def _clean_schema_for_gemini(self, schema):
        """
        Remove fields that Gemini doesn't support from JSON schema.
        Gemini doesn't support: title, examples, default, etc.
        """
        if not isinstance(schema, dict):
            return schema

        # Fields to remove (not supported by Gemini)
        unsupported_fields = {'title', 'examples', 'default', 'additionalProperties', 'const'}

        cleaned = {}
        for key, value in schema.items():
            if key in unsupported_fields:
                continue

            # Handle special cases
            if key == 'type' and isinstance(value, list):
                # If type is an array like ["string", "null"], take first valid type
                cleaned[key] = value[0] if value else 'string'
            elif isinstance(value, dict):
                # Recursively clean nested objects
                cleaned[key] = self._clean_schema_for_gemini(value)
            elif isinstance(value, list):
                # Clean items in arrays
                cleaned[key] = [
                    self._clean_schema_for_gemini(item) if isinstance(item, dict) else item
                    for item in value
                ]
            else:
                cleaned[key] = value

        return cleaned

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


# Global client instance (singleton pattern)
_ai_client_instance = None


def get_ai_client() -> MultiProviderAIClient:
    """Get or create the global AI client instance"""
    global _ai_client_instance
    if _ai_client_instance is None:
        _ai_client_instance = MultiProviderAIClient()
    return _ai_client_instance


def reset_ai_client():
    """Reset the global AI client (useful for testing or switching providers)"""
    global _ai_client_instance
    _ai_client_instance = None