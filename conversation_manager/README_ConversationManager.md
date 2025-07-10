# ConversationManager

The `ConversationManager` class manages a call-based conversation history with an AI assistant, using OpenAI's Chat API. It handles initialization, message logging, context management, function calling, and message persistence for each call session identified by a `call_sid`.

## Features

- Initializes conversation context for a call session.
- Loads and maintains system prompts.
- Manages role-based messages (user, assistant, system).
- Supports OpenAI function calling.
- Interacts with external APIs to store and retrieve message history.
- Designed for voice or text-based conversational bots.

## Usage

```python
from conversation_manager import ConversationManager

manager = ConversationManager(call_sid="CALL_SID_HERE")
response = manager.process_user_input("Hello, how are you?")
print(response)
```

---

## Constructor

### `__init__(call_sid: str)`

Initializes a new `ConversationManager` instance for a unique call session.

- Loads environment variables for OpenAI config.
- Sets API headers and initializes OpenAI client with `httpx` for timeout control.
- Retrieves conversation history and appends a system prompt if empty.

---

## Methods

### `process_user_input(user_input: str) -> str`

Main interaction method.

- Adds user input to the call history.
- Calls the AI to get a response based on the conversation context.
- Logs the assistant's response.
- Returns the assistant's reply.

---

### `get_ai_reponse(functions: Optional[list] = None) -> str`

Calls the OpenAI Chat Completion API using the stored conversation history.  
Supports function calling if `functions` are passed.

- Returns AI-generated response.
- Adds the response to the conversation history.

---

### `add_call_conversation(call_sid: str, role: str, content: str, function_name: Optional[str] = None, function_call: Optional[dict] = None) -> dict`

Posts a message (system/user/assistant) to the external `/call-history/conversation/add` API.

---

### `get_call_conversation() -> list`

Fetches existing call conversation from `/call-history/conversation/list` API.  
Returns formatted list of conversation messages with metadata.

---

### `initiate_system_prompt() -> bool`

Adds a predefined system prompt from `prompts/system_prompt.txt` if the conversation is empty.

---

### `_load_functions() -> list`

Loads OpenAI-compatible function schemas from `config/functions.json` to support dynamic function calling.

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `OPENAI_API_KEY` | Your OpenAI API Key | **Required** |
| `OPENAI_MODEL` | Model name (e.g. `gpt-4`) | `DEFAULT_MODEL_NAME` |
| `OPENAI_MAX_TOKENS` | Token limit | `DEFAULT_MAX_TOKENS` |
| `OPENAI_TEMPERATURE` | Temperature for sampling | `DEFAULT_TEMPERATURE` |
| `OPENAI_MAX_RETRIES` | Max retry attempts | `DEFAULT_MAX_RETRIES` |
| `OPENAI_TIMEOUT_SECONDS` | Timeout for API calls | `DEFAULT_TIMEOUT_SECONDS` |
| `API_BASE_URL` | Base URL for backend API | `DEFAULT_BASE_URL` |

---

## Dependencies

- `openai`
- `httpx`
- `requests`
- `os`, `json`, `logging`, `typing`, `dotenv`

---

## Directory Structure

```
project/
│
├── conversation_manager.py
├── config/
│   └── functions.json
└── prompts/
    └── system_prompt.txt
```

---

## Notes

- This class is session-aware. Each `call_sid` represents a unique AI conversation instance.
- Can be integrated into both voice assistants and chatbots.
- Supports external persistence and history replay.

---