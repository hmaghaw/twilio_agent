from conversation_manager.conversation_manager import ConversationManager
import asyncio
import random
import string

def generate_random_string(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    return ''.join(random.choices(characters, k=length))



async def run():
    random_string = generate_random_string(min_length=10, max_length=10)
    #call_sid = f"hany_{random_string}"
    call_sid = f"hany_12340024"
    business_phone = "+16473605789"
    customer_phone = "+12897072006"
    #customer_phone = "+16476248506"
    language = "ar"
    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    response = await conversation.get_ai_reponse()
    content = response["content"]
    print(content)
    while True:
        user_input = input("You: ")
        if user_input.lower() == 'exit':
            print("Ending conversation...")
            break
        ai_response = await conversation.process_user_input(user_input)
        if ai_response['role'] == "assistant":
            print(ai_response['content'])
        elif ai_response['role'] == "function":
            response = await conversation.get_ai_reponse()
            content = response["content"]
            print(content)
if __name__ == '__main__':
    asyncio.run(run())