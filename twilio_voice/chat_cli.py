from conversation_manager.conversation_manager import ConversationManager
import asyncio
import random
import string
from datetime import datetime, timezone
import redis
import httpx
from openai import OpenAI
import os

redis_pool = redis.ConnectionPool(
    host=os.getenv("REDIS_HOST"),          # or "localhost" if running locally
    port=os.getenv("REDIS_PORT"),
    db=os.getenv("REDIS_DB"),
    decode_responses=True
)
redis_client = redis.Redis(connection_pool=redis_pool)

openai_client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY"),
    http_client=httpx.Client(
        timeout=httpx.Timeout(int(os.getenv('OPENAI_TIMEOUT_SECONDS', 30)), connect=10.0),
        limits=httpx.Limits(max_keepalive_connections=5, max_connections=10)
    )
)

def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))



async def run():
    random_string = generate_random_string(min_length=10, max_length=10)
    call_sid = f"hany_{random_string}"
    #call_sid = f"hany_123450001"
    #business_phone = "+17055355550" # Afghan Grill
    #business_phone = "+13656155550" # Afghan Palace
    #business_phone = "+13657995270" # Nora Cakes
    #business_phone = "+13655999907" # Afgan test prod
    #business_phone = "+14374944591" # Munasaba
    business_phone = "+16474905987" # Masrawy
    customer_phone = "+16476248506"
    conversation = ConversationManager(openai_client, redis_pool, call_sid, business_phone, customer_phone)
    voice = conversation.get_conversation_voice()
    response = conversation.get_ai_response()
    content = response["content"]
    print(content)

    while True:
        voice = conversation.get_conversation_voice()
        print(voice)
        user_input = input("You: ")
        ai_response = conversation.handle_user_input(user_input)

        if ai_response == 'Hangup':
            print("Ending conversation...")
            now = datetime.now(timezone.utc)
            timestamp = now.strftime('%a, %d %b %Y %H:%M:%S %z')
            conversation.sync_redis_with_db(timestamp)
            break
        print(ai_response)
if __name__ == '__main__':
    asyncio.run(run())