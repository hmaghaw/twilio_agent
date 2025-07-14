from conversation_manager.conversation_manager import ConversationManager
import asyncio
async def run():

    call_sid = "CAeebdc776cf8e82236d6500fc2c6c2shady1"
    business_phone = "+16473605789"
    customer_phone = "+12897072006"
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