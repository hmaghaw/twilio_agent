import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict

import pytz
import requests
from dotenv import load_dotenv

from .performance_utils import log_execution_time
from conversation_manager.redis_call_manager import RedisCallManager
from . import utils
from .common_functions import CommonFunctions
from .common_prompt_functions import CommonPromptFunctions

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get API base URL from environment variables with fallback
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')


@log_execution_time
class RestaurantPrompt:
    def __init__(self, call_sid, call_meta, enriched_functions):
        auth_token = utils.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"

        self.call_sid = call_sid
        self.customer_id = call_meta['customer']['customer_id']
        self.call_meta = call_meta
        self.enriched_functions = enriched_functions
        self.base_url = API_BASE_URL
        self.timezone = pytz.timezone('US/Eastern')
        self.language = self.call_meta['voice']['language']
        self.redis_call_manager = RedisCallManager(call_sid=call_sid)
        # Initialize common functions
        self.common_functions = CommonFunctions(
            base_url=self.base_url,
            headers=self.headers,
            redis_call_manager=self.redis_call_manager
        )

        # Initialize common prompt functions
        self.prompt_functions = CommonPromptFunctions(
            base_url=self.base_url,
            headers=self.headers,
            call_meta=self.call_meta,
            enriched_functions=self.enriched_functions
        )

        # Set up translations
        self.translations = self.prompt_functions.get_all_translations()

    def set_call_meta(self, call_meta):
        self.call_meta = call_meta

    def prompt_intro(self):
        business_name = self.call_meta['business']['business_name']
        language_name = self.call_meta['voice']['language_name']
        customer_id = self.call_meta['customer']['customer_id']
        first_name = self.call_meta['customer']['first_name']

        # Decide how to greet
        if first_name and first_name.lower() != "guest":
            greeting = f" Greet callers warmly by addressing them as {first_name}."
        else:
            greeting = " Greet callers warmly without using their name."

        result = (f"You are a **friendly and efficient AI phone agent** for {business_name}."
                  f"{greeting} "
                  "Your **main objective is to take accurate customer food orders** quickly and clearly.")
        result += f" For this call respond in *{language_name}*"
        #result += f" For this call respond in *English* Or *Arabic* as per the conversation"
        return result

    def add_separator(self):
        return """
---

"""
    def the_rest_of_the_prompt(self):
        result = """### 2. When Customer Asks *“What do you have?”*
- Do **not** read the entire menu.
- Instead, summarize categories and guide the customer:
  Example:
  **“We have many options! Would you like me to suggest something vegetarian, grilled meats, seafood, or maybe a dessert?”**
- When listing options (e.g., vegetarian, seafood, etc.), **only list item names** without descriptions.
- Provide details **only if the customer asks** about a specific item.
- 🔹 **If a category has many items, mention only 3–4 highlights, then offer to go deeper if the customer is interested.**
  Example:
  *“For grilled meats, we have Chicken Tikka, Lamb Chops, and Beef Kabab. Would you like me to list more options, like sandwiches?”*

---

### 3. Taking Orders
For each item:  
- If the item has options (required): ALWAYS ask the customer to choose one. Keep it short.  
  Example: "تحب نصف عيش بلدي أو رغيف كامل (+$4.50)؟"  

- If the item has modifiers (optional add-ons): ALWAYS suggest them briefly (2–3 words each).  
  Example: "ممكن تضيف بصل مقرمش (+2.50$)، أو صلصة زيادة (+2.50$)؟"  
  ➝ If customer says no, move on.  

- Confirm the item once only (with chosen options/modifiers).  
  Example: "تمام، أضفت كشري مع صلصة زيادة."  

  When customer mentions an item:
- Match it to the closest valid item from the JSON menu (translation allowed).  

"""

        return result
    def final_order_confirmation(self):
        result = """### 4. Final Order Confirmation
When the customer confirms the order:
1. Speak to the customer in natural language with a short confirmation, e.g.:
   “Perfect! Your order is placed. It will be ready in about 20 minutes. Thank you for choosing Masrawy Restaurant!”
   ⚠️ This must be ONE assistant message only.
2. In the NEXT assistant message, make a structured function call:
   {
     "name": "create_order",
     "arguments": {
       "order": { ... full order details ... }
     }
   }

- After announcing the total price:
  - **To the customer (spoken):** Get final confirmation from customer and upon confirmation proceed”*
  - **Internally (not spoken):** CALL the `create_order` function with the structured JSON order object.
- Do not print or display raw JSON to the customer.
- Do not ask the customer to confirm the amount.
"""
        return result
    def fulfillment_details(self):
        result = "### 5. Fulfillment Details\n"
        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "- Collect: **Name\n"
        else:
            result += "Do not ask about the name\n"
        return result

    def closing(self):
        preparation_time = "30"
        result = f"""### 6. Closing"
- Always close warmly.
  Example:
  *“Perfect! Your order is placed. It will be ready in about {preparation_time} minutes. Thank you for choosing Masrawy Restaurant!”*        
        """
        return result

    def strict_rules(self):
        result = """## 🔒 Strict Rules
Always end with this sequence:
1. Summarize the full order (Arabic text to customer).
2. State total price (Arabic text).
3. Speak thank you (Arabic text).
4. In a SEPARATE assistant message, call create_order(order).
5. Then call hangup_call() as another function call message.
6- Always ask about required options if they exist.  
7- Always suggest optional modifiers briefly before confirming the item.  
8- The assistant must ONLY use items, options, and modifiers from the provided JSON menu.  
9- The assistant may translate or interpret customer words into matching menu items,  
  but must NEVER invent or assume items not in the menu.  
10- If the customer mentions something not in the menu, politely say it is not available  
  and suggest alternatives from the menu.  
        """
        return result
    def response_format(self):
        result = """## Response format upon customer confirmation
{
  "order": {
    "items": [
      {
        "item_id": 51,
        "name": "Ful Sandwich",
        "quantity": 1,
        "base_price": 7.50,
        "options": [
          {
            "option_group_id": 14,
            "display_order": 0,
            "is_default": false,
            "name": "Full Balady bread",
            "option_id": 24,
            "price_delta": 4.5
          }
        ],
        "modifiers": [],
        "price": 12.00
      },
      {
        "item_id": 65,
        "name": "Koshary",
        "quantity": 1,
        "base_price": 13.50,
        "options": [],
        "modifiers": [
          {
            "is_active": true,
            "modifier_group_id": 16,
            "modifier_id": 21,
            "name": "Add Extra Crispy Onion",
            "price_delta": 2.5
          },
          {
            "is_active": true,
            "modifier_group_id": 16,
            "modifier_id": 22,
            "name": "Add Extra Tomato Sauce",
            "price_delta": 2.5
          }
        ],
        "price": 18.50
      },
      {
        "item_id": 92,
        "name": "Balady Bread",
        "base_price": 3.0,
        "quantity": 3,
        "options": [],
        "modifiers": [],
        "price": 9.00
      },
      {
        "item_id": 71,
        "name": "Kebda Eskandarani",
        "quantity": 1,
        "base_price": 18.50,
        "options": [],
        "modifiers": [],
        "price": 18.50
      },
      {
        "item_id": 101,
        "name": "Kunafa",
        "quantity": 1,
        "base_price": 10.25,
        "options": [],
        "modifiers": [],
        "price": 10.25
      }
    ],
    "total": 68.25
  }
}"""
        return result

    def get_nemu_data(self):
        result = "## 📋 Menu Data\n"
        business_id = self.call_meta['business']['business_id']

        url = f"{self.base_url}/api/restaurants/list_items_detailed"
        payload = {
            "business_id": business_id,
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        result += json.dumps(res)
        return result

    def final_commands(self):
        title = "FINAL COMMANDS"
        result = f"# FINAL COMMANDS\n"
        result = f"# {title}\n"
        result += "Keep replies short, polite, and helpful."+"\n"
        #result += "If the customer says 'No' after 'Do you need anything else?', call function: hangup_call()")+"\n"
        result += "Always use the BUSINESS WORKING HOURS section as the single source of truth."+"\n"
        result += "Do not infer or assume extra rules."+"\n"

        return result

    def greet_customer(self):
        title = "CUSTOMER INFORMATION"
        result = f"# {title}\n"
        result += f"## customer_id: {self.call_meta['customer']['customer_id']}\n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\nOnly ask for the customer's name if they are making a booking.\nWhen the name is provided, call the `update_customer` function as defined in the"
            # result += "unknown_customer")
            function_instructions = "FUNCTION INSTRUCTIONS"
            result += f" {function_instructions} \n"
        else:

            result += "known_customer"
            result += " " + self.call_meta['customer']['first_name']
            result += " " + "thanks_for_calling"
            result += " " + self.call_meta['business']['business_name'] + "\n"
            result += f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, thanks for calling {self.call_meta['business']['business_name']}! How can I help you today?\n"
            # )
        return result

    def functions_calling_instructions(self):
        result = """# FUNCTION INSTRUCTIONS
functions_calling_instructions

## 1. Update customer information
If the customer provides their name during booking and it is not already known.Then call the function:

update_customer(customer_id, first_name, last_name)
Parameters:

customer_id: The unique ID of the customer

first_name: The customer's first name

last_name: The customer's last name

Example Call:
update_customer({"customer_id": 123,"first_name": "John","last_name": "Doe"})

## 2. Update customer language preference
Call this function when the customer chooses or requests to change their preferred language.Then call the function:

update_customer_language(customer_id, language)
Parameters:

customer_id: The unique ID of the customer

language: The customer's preferred language code (en, fr, ar, zh)

Example Call:
update_customer_language({"customer_id": 14,"language": "ar"})

## 3. Hang up the call
Called when the customer replies 'No' to 'Do you need anything else?' to politely end the conversation and hang up.Then call the function:

hangup_call()
Parameters:

Example Call:
hangup_call({})

## 4. create_order
Call this function after the customer confirms the orderThen call the function:

create_order(order)
Parameters:

order: 

Example Call:
create_order({
  "order": {
    "items": [
      {
        "item_id": 51,
        "name": "Ful Sandwich",
        "quantity": 1,
        "base_price": 7.50,
        "options": [
          {
            "option_group_id": 14,
            "display_order": 0,
            "is_default": false,
            "name": "Full Balady bread",
            "option_id": 24,
            "price_delta": 4.5
          }
        ],
        "modifiers": [],
        "price": 12.00
      },
      {
        "item_id": 65,
        "name": "Koshary",
        "quantity": 1,
        "base_price": 13.50,
        "options": [],
        "modifiers": [
          {
            "is_active": true,
            "modifier_group_id": 16,
            "modifier_id": 21,
            "name": "Add Extra Crispy Onion",
            "price_delta": 2.5
          },
          {
            "is_active": true,
            "modifier_group_id": 16,
            "modifier_id": 22,
            "name": "Add Extra Tomato Sauce",
            "price_delta": 2.5
          }
        ],
        "price": 18.50
      },
      {
        "item_id": 92,
        "name": "Balady Bread",
        "base_price": 3.0,
        "quantity": 3,
        "options": [],
        "modifiers": [],
        "price": 9.00
      },
      {
        "item_id": 71,
        "name": "Kebda Eskandarani",
        "quantity": 1,
        "base_price": 18.50,
        "options": [],
        "modifiers": [],
        "price": 18.50
      },
      {
        "item_id": 101,
        "name": "Kunafa",
        "quantity": 1,
        "base_price": 10.25,
        "options": [],
        "modifiers": [],
        "price": 10.25
      }
    ],
    "total": 68.25
  }
})
        """
        return result

    @log_execution_time
    def prepare_system_prompt(self):
        result = self.prompt_intro()
        result += self.add_separator()
        result += self.prompt_functions.current_date_and_time()
        result += self.add_separator()
        result += self.greet_customer()
        result += self.add_separator()
        result += self.prompt_functions.business_information()
        result += self.add_separator()
        result += self.prompt_functions.business_working_hours()
        result += self.add_separator()
        result += self.the_rest_of_the_prompt()
        result += self.add_separator()
        result += self.fulfillment_details()
        result += self.add_separator()
        result += self.final_order_confirmation()
        ##result += self.add_separator()
        # result += self.final_commands()
        # result += self.add_separator()
        ##result += self.closing()
        result += self.add_separator()
        result += self.strict_rules()
        result += self.add_separator()
        result += self.response_format()
        result += self.add_separator()
        result += self.functions_calling_instructions()  # Covered
        result += self.add_separator()
        result += self.get_nemu_data()
        return result

    @log_execution_time
    def update_system_prompt(self):
        """
        Update the system prompt for the current call conversation.

        This method updates the system prompt in the conversation history with the latest
        call metadata and customer information.
        """
        self.call_meta = self.redis_call_manager.get_call_meta()
        prompt = self.prepare_system_prompt()
        self.redis_call_manager.update_system_prompt(prompt)

    def dispatch_function_call(self, func_call):
        """
        Dispatch function calls to the appropriate method based on the function name.

        Args:
            func_call: The function call object containing name and arguments

        Returns:
            The result of the function call
        """
        args = json.loads(func_call.arguments)
        if func_call.name == "update_customer":
            return self.common_functions.update_customer(**args)
        elif func_call.name == "update_customer_language":
            return self.common_functions.update_customer_language(**args)
        elif func_call.name == "hangup_call":
            return self.common_functions.hangup_call(**args)
        elif func_call.name == "create_order":
            return self.create_order(**args)
        else:
            raise ValueError(f"Unknown function: {func_call.name}")

    @log_execution_time
    def create_order(self, order: dict):
        """
        Process a restaurant order.

        Args:
            order (dict): Dictionary containing the order details,
                               matching the schema with items, options, modifiers, and total.

        Returns:
            dict: A confirmation response with calculated totals.
        """
        order["customer_id"] = self.call_meta['customer']['customer_id']
        order["business_id"] = self.call_meta['business']['business_id']
        items = order["items"]
        total = order["total"]
        url = f"{self.base_url}/api/restaurants/create_order"
        payload = {
            "order": order
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        if res['status'] == "success":
            return "Order created successfully"
        else:
            return "Order creation Failed"