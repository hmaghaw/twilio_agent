from conversation_manager.conversation_manager import ConversationManager
import asyncio
async def run():

    call_sid = "Saturday-2025-07-16"
    business_phone = "+16473605789"
    customer_phone = "+16476248506"
    conversation = ConversationManager(call_sid, business_phone, customer_phone)
    response = await conversation.get_ai_reponse()
    print(response)
    while True:
        user_input = input("You: ")
        if user_input.lower() == 'exit':
            print("Ending conversation...")
            break
        ai_response = await conversation.process_user_input(user_input)
        print(ai_response)

if __name__ == '__main__':
    asyncio.run(run())