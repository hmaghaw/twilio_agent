from conversation_manager.conversation_manager import ConversationManager
#from conversation_manager.multi_provider_ai_client import get_ai_client
import asyncio
import random
import string
from datetime import datetime, timezone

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
    #business_phone = "+16474905987" # Masrawy
    #business_phone = "+13434299992" # Masrawy
    business_phone = "+13433144448" # Gohar Car Rental
    #customer_phone = "+16476248506"
    customer_phone = "+16478724666"
    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    await conversation.initialize()
    #conversation.client = get_ai_client(conversation.system_prompt, conversation.mcp_tools, conversation.mcp_session_id)
    voice = conversation.get_conversation_voice()
    # response = await conversation.get_ai_response()
    # content = response["content"]
    # print(content)

    print(conversation.first_message())
    while True:
        voice = conversation.get_conversation_voice()
        print(voice)
        user_input = input("You: ")
        ai_response = await conversation.handle_user_input(user_input)

        if ai_response == 'Hangup':
            print("Ending conversation...")
            now = datetime.now(timezone.utc)
            timestamp = now.strftime('%a, %d %b %Y %H:%M:%S %z')
            conversation.sync_redis_with_db(timestamp)
            break
        print(ai_response)
if __name__ == '__main__':
    asyncio.run(run())