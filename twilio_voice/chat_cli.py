from conversation_manager import ConversationManager
call_sid = "cli-session-005"
conversation = ConversationManager(call_sid)
if conversation.new_conversation:
    x = conversation.get_ai_reponse()
    print(x)
while True:
    user_input = input("You: ")
    if user_input.lower() == 'exit':
        print("Ending conversation...")
        break
    print(conversation.process_user_input(user_input))

