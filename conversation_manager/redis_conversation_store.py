import redis
import json
import requests
import logging
from typing import Optional, Dict, List
from .performance_utils import log_execution_time
logger = logging.getLogger(__name__)
@log_execution_time
class RedisConversationStore:
    def __init__(self, redis_host='localhost', redis_port=6379, redis_db=0, base_url='', headers=None):
        self.redis = redis.Redis(host=redis_host, port=redis_port, db=redis_db, decode_responses=True)
        self.base_url = base_url.rstrip('/')
        self.headers = headers or {}

    @log_execution_time
    def add_call_conversation(self, call_sid: str, role: str, content: str,
                              function_name: Optional[str] = None,
                              function_payload: Optional[Dict] = None) -> Dict:
        """
        Add a message to Redis for the given call_sid
        """
        if function_name is None:
            payload = {
                "role": role,
                "content": content
            }
        else:
            if role == "assistant":
                payload = {
                    "role": role,
                    "content": None,
                    "function_call": {
                        "name": function_name,
                        "arguments": function_payload
                    }
                }
            elif role == "function":
                payload = {
                    "role": role,
                    "name": function_name,
                    "content": content
                }

        try:
            self.redis.rpush(call_sid, json.dumps(payload))
            return {"status": "success", "message": "Stored in Redis"}
        except Exception as e:
            logger.error(f"Redis error: {e}")
            return {"status": "error", "message": f"Redis failure: {str(e)}"}

    @log_execution_time
    def get_call_conversation(self, call_sid: str) -> List[Dict]:
        """
        Retrieve and format conversation from Redis for the given call_sid
        """
        try:
            raw_messages = self.redis.lrange(call_sid, 0, -1)
            result = [json.loads(msg) for msg in raw_messages]
            if len(result) == 0:
                pass
            return result
        except Exception as e:
            logger.error(f"Error retrieving from Redis: {e}")
            return []

    def update_system_prompt(self, call_sid: str, prompt: Dict):
        record = {"role": "system", "content": prompt}
        key_exists = self.redis.exists(call_sid)

        if key_exists and self.redis.llen(call_sid) > 0:
            # Overwrite first item
            self.redis.lset(call_sid, 0, json.dumps(record))
        else:
            # Create new list starting with system prompt
            self.redis.rpush(call_sid, json.dumps(record))

    def sync_to_mysql(self, call_sid: str) -> Dict:
        """
        Sync the Redis conversation into MySQL using the existing HTTP API
        """
        url = f"{self.base_url}/call-conversation/add"

        try:
            messages = self.redis.lrange(call_sid, 0, -1)
            if not messages:
                return {"status": "empty", "message": "No messages in Redis"}

            for raw in messages:
                payload = json.loads(raw)
                payload["call_sid"] = call_sid
                resp = requests.post(url, json=payload, headers=self.headers)
                resp.raise_for_status()

            self.redis.delete(call_sid)
            return {"status": "success", "message": f"Synced {len(messages)} messages to MySQL"}
        except Exception as e:
            logger.error(f"Sync error: {e}")
            return {"status": "error", "message": str(e)}
