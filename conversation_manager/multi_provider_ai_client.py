"""
Multi-Provider AI Client
Supports: OpenAI, Gemini, Claude (Anthropic), DeepSeek
Controlled by AI_MODEL environment variable
"""

import os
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
            model_name = os.getenv('GEMINI_MODEL', 'gemini-1.5-flash')
            self.client = genai.GenerativeModel(model_name)
            logger.info(f"✅ Gemini client initialized with model: {model_name}")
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
        """Get completion from Google Gemini"""
        # Convert messages to Gemini format
        gemini_messages = []
        system_instruction = None

        for msg in messages:
            if msg['role'] == 'system':
                system_instruction = msg['content']
            elif msg['role'] == 'user':
                gemini_messages.append({
                    'role': 'user',
                    'parts': [msg['content']]
                })
            elif msg['role'] == 'assistant':
                gemini_messages.append({
                    'role': 'model',
                    'parts': [msg['content']]
                })

        # Configure generation
        generation_config = {
            'temperature': temperature,
            'max_output_tokens': max_tokens,
        }

        # Create chat
        if system_instruction:
            model = self.client
            model._system_instruction = system_instruction
            chat = model.start_chat(history=gemini_messages[:-1] if len(gemini_messages) > 1 else [])
        else:
            chat = self.client.start_chat(history=gemini_messages[:-1] if len(gemini_messages) > 1 else [])

        # Get response
        response = chat.send_message(
            gemini_messages[-1]['parts'][0] if gemini_messages else '',
            generation_config=generation_config
        )

        return {
            'role': 'assistant',
            'content': response.text
        }

    async def _get_claude_completion(self, messages, temperature, max_tokens, tools, tool_choice):
        """Get completion from Anthropic Claude"""
        model = os.getenv('CLAUDE_MODEL', 'claude-3-5-sonnet-20241022')

        # Extract system message
        system_message = None
        claude_messages = []

        for msg in messages:
            if msg['role'] == 'system':
                system_message = msg['content']
            else:
                claude_messages.append({
                    'role': msg['role'],
                    'content': msg['content']
                })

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
                result['tool_calls'].append({
                    'id': block.id,
                    'type': 'function',
                    'function': {
                        'name': block.name,
                        'arguments': str(block.input)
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