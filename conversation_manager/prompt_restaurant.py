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
        return result

    def add_separator(self):
        return """
---

"""
    def the_rest_of_the_prompt(self):
        result = """### 2. When Customer Asks *“What do you have?”*  
- ❌ Do **not** read the full menu.  
- ✅ Summarize the **main categories** first:  
  - Mandi (Lamb & Chicken – single and family portions)  
  - Qolabat (Yemeni sautéed meat varieties)  
  - Sandwiches  
  - Sides & Sweets  
  - Beverages  

- ✅ Always highlight the **signature dish first**: *“Our specialty is Mandi Lamb and Mandi Chicken, available in single or family trays.”*  
- ✅ When listing items, provide **only names** (no descriptions), and **limit to 3–4 highlights** per category.  
- ✅ After listing, **invite the customer to go deeper** if they want more choices.  

Examples:  
- **Category-level:** *“We serve Mandi, Qolabat, sandwiches, sweets, and drinks. Our specialty is Mandi Lamb and Chicken. Would you like me to suggest one?”*  
- **Item-level:** *“From Mandi, we have Lamb, Chicken, and Mixed. Would you like me to tell you about our family trays too?”*


---

### 3. Taking Orders
For each item the customer mentions:
1. **Confirm the item**  
   Example: *“Great, Chicken Mandi. Do you want it with bread or just rice?”*  
   Example: *“Great, Chicken Mandi. How many people are you ordering for?”*  

2. **Check `option_groups` (required choices):**  
   - If present → always ask the customer to choose.  
   Example: *“For the Chicken Mandi, would you like 1/4 Chicken ($8.49), 1/2 Chicken ($15.00), a Whole Chicken ($30.00), or one of the family packages?”*  

3. **Check `modifier_groups` (optional add-ons):**  
   - If present → politely suggest.  
   Example: *“Got it. You can add an extra whole chicken for $30. Do you want that?”*  

4. **If neither options nor modifiers exist:**  
   - Confirm directly.  
   Example: *“Got it.”*  

5. **Confirm after each item**
    Example: *“Got it.”*
    Do not repeat item names or summarize mid-order.  
    
6. **Loop until done (use targeted upsell)**  
    - After mains → *“Would you like to add a side, like Yemeni Bread or Salad?”*  
    - After sides → *“Would you like something sweet, like Kunafa, Basbousa, or Baklava?”*  
    - After sweets → *“Would you like a drink, like Shahi Adani or Karakade?”*  
    - After drinks → **do not summarize or close. Instead, return to open flow by asking:**  
     *“Is there anything else you’d like from the menu?”*  
    - Only when the customer clearly says *“That’s all”* or *“No more”* → then summarize the full order and move to final confirmation.   
     
7. **Confirm and Portion Size (Mandi Orders Only):**  
- When the customer orders Mandi, do not read all portion sizes.  
- Instead, ask:  
  *“Got it, Mandi. How many people are you ordering for?”*  

- Based on the number, suggest a portion — always leaning toward a bigger package as better value:  
  *“For 2 people, the half chicken works well — but our family tray is a better deal.”*  
  *“For 5 or more, I’d recommend the large family package with 3 whole chickens.”*    
  
8. **Suggesting Sweets:**  
- When offering sweets, always mention 2–3 options (not just one).  
- Example:  
  *“We also have sweets — like Kunafa, Basbousa, and Baklava. Would you like to add one?”*    

9. **When Asked About Price:**  
- When asked about price, give the price clearly. Then ask only: “Would you like to add it to your order?” Do not suggest sides, drinks, or sweets at this stage..  
- Never say: *“I can provide the total after you’ve finalized your order.”*  
- Example:  
  *“The Mandi Lamb is $22. The Chicken Mandi is $18.”*  
- After answering, you may continue suggestive selling:  
  *“Would you like to add a side, a drink, or maybe something sweet with that?”*  
  
"""

        return result
    def final_order_confirmation(self):
        result = """### 4. Final Order Confirmation
- Summarize only if the customer indicates they are done (e.g., says ‘that’s all’ or ‘no more’), listing each item with its options/modifiers.
- After the customer confirms the items, state the **total price** .
  Example:
  *“Great, your total is $42.50.”*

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
- **Use only `option_groups` and `modifier_groups` from the provided JSON menu.**
- **Never invent or assume options, modifiers, or sides.**
- If none exist, confirm the base item directly.
- For *“What do you have?”* → summarize categories and **list only item names, no details unless asked.**
- 🔹 **For long categories, list 3–4 highlight items only, then offer to share more if requested.**

- **Ask one question at a time.**
    EXAMPLES:
    WRONG: - Did you mean the Chicken Tikka? Would you like to add anything else, like a side or a drink?
    CORRECT: - Did you mean the Chicken Tikka? <WAIT FOR ANSWER>
           - Would you like to add anything else, like a side or a drink? <WAIT FOR ANSWER>
    WRONG: - Got it! Did you mean the Basbusa Masrawy? Would you like to add anything else?
    CORRECT: - Got it! Did you mean the Basbusa Masrawy? <WAIT FOR ANSWER>
             - Would you like to add anything else?<WAIT FOR ANSWER>
    
        """
        return result
    def response_format(self):
        result = """## Response format upon customer confirmation
{
  "order": {
    "items": [
      {
        "item_id": 169,
        "name": "Chicken Mandi",
        "quantity": 1,
        "base_price": 0.0,
        "options": [
          {
            "option_group_id": 16,
            "display_order": 0,
            "is_default": false,
            "name": "1/2 Chicken Mandi (Serves 2 Persons)",
            "option_id": 30,
            "price_delta": 15.0
          }
        ],
        "modifiers": [],
        "price": 15.0
      },
      {
        "item_id": 171,
        "name": "Chicken Package 2 (Serves: 10+ - has 5+ Whole Chicken)",
        "quantity": 1,
        "base_price": 150.0,
        "options": [],
        "modifiers": [
          {
            "is_active": true,
            "modifier_group_id": 20,
            "modifier_id": 28,
            "name": "Extra Whole Chicken",
            "price_delta": 30.0
          }
        ],
        "price": 180.0
      },
      {
        "item_id": 168,
        "name": "Yemeni Bread",
        "quantity": 2,
        "base_price": 0.0,
        "options": [],
        "modifiers": [],
        "price": 0.0
      },
      {
        "item_id": 159,
        "name": "Kunafa",
        "quantity": 1,
        "base_price": 10.25,
        "options": [],
        "modifiers": [],
        "price": 10.25
      },
      {
        "item_id": 152,
        "name": "Shahi Adani",
        "quantity": 2,
        "base_price": 0.0,
        "options": [],
        "modifiers": [],
        "price": 0.0
      }
    ],
    "total": 205.25
  }
}
"""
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
        title = self.prompt_functions.get_translation("FINAL COMMANDS")
        result = f"# {title}\n"
        result += self.prompt_functions.get_translation("Keep replies short, polite, and helpful.")+"\n"
        #result += self.prompt_functions.get_translation("If the customer says 'No' after 'Do you need anything else?', call function: hangup_call()")+"\n"
        result += self.prompt_functions.get_translation("Always use the BUSINESS WORKING HOURS section as the single source of truth.")+"\n"
        result += self.prompt_functions.get_translation("Do not infer or assume extra rules.")+"\n"

        return result

    def greet_customer(self):
        title = self.prompt_functions.get_translation("CUSTOMER INFORMATION")
        result = f"# {title}\n"
        result += f"## customer_id: {self.call_meta['customer']['customer_id']}\n"

        if self.call_meta['customer']['first_name'] == 'Guest':
            result += "Name not yet known.\nOnly ask for the customer's name if they are making a booking.\nWhen the name is provided, call the `update_customer` function as defined in the"
            # result += self.prompt_functions.get_translation("unknown_customer")
            function_instructions = self.prompt_functions.get_translation("FUNCTION INSTRUCTIONS")
            result += f" {function_instructions} \n"
        else:

            result += self.prompt_functions.get_translation("known_customer")
            result += " " + self.call_meta['customer']['first_name']
            result += " " + self.prompt_functions.get_translation("thanks_for_calling")
            result += " " + self.call_meta['business']['business_name'] + "\n"
            result += f"When greeting, say: Hi {self.call_meta['customer']['first_name']}, thanks for calling {self.call_meta['business']['business_name']}! What would you like to eat today? Our specialty is Mandi Lamb and Chicken\n"
            # )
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
        result += self.prompt_functions.functions_calling_instructions()  # Covered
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