from conversation_manager import ConversationManager
import asyncio
async def run():
    call_sid = "cli-session-005"
    conversation = ConversationManager(call_sid)
    if conversation.new_conversation:
        x = await conversation.get_ai_reponse()
        print(x)
    while True:
        user_input = input("You: ")
        if user_input.lower() == 'exit':
            print("Ending conversation...")
            break
        print(await conversation.process_user_input(user_input))



if __name__ == '__main__':
    asyncio.run(run())