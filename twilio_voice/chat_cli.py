from conversation_manager.conversation_manager import ConversationManager
import asyncio
async def run():
    call_sid = "cli-session-005"
    conversation = ConversationManager(call_sid=call_sid)
    while True:
        user_input = input("You: ")
        if user_input.lower() == 'exit':
            print("Ending conversation...")
            break
        ai_response = await conversation.process_user_input(user_input)
        print(ai_response)

if __name__ == '__main__':
    asyncio.run(run())