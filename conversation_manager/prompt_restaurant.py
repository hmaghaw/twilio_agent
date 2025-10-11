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
import random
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
        #self.translations = self.prompt_functions.get_all_translations()


    def set_call_meta(self, call_meta):
        self.call_meta = call_meta

    def add_separator(self):
        return """
---

"""

    def build_upselling_rules(self, menu_json):
        """
        Dynamically build upselling rules text for an AI agent based on menu categories and items.
        - No hardcoded categories or items.
        - Picks random items for example dialogue.
        """
        categories = menu_json.get("categories", [])
        menu = menu_json.get("menu", [])

        # Map category to top 3 item names
        category_items = {}
        for cat in menu:
            cat_name = cat["category"]
            items = cat.get("items", [])
            highlights = [item["name"] for item in items[:3]]
            category_items[cat_name] = highlights

        # For upselling suggestions: each category suggests all other categories
        cross_sell_map = {cat: [c for c in categories if c != cat] for cat in categories}

        # Build rules text
        rules_text = "- After the customer confirms an item and quantity, **always offer additional suggestions from other categories** to increase the order value.\n"
        rules_text += "- Use the categories below to suggest complementary items:\n"

        for cat, others in cross_sell_map.items():
            if others:
                suggestion_text = ", ".join([f"**{s}**" for s in others[:3]])
                rules_text += f"  - From **{cat}** → suggest {suggestion_text}.\n"

        rules_text += "\n- 📝 When making a suggestion, **highlight 2–3 popular items** from the category, then offer more if interested.\n"
        # rules_text += "  Example:\n"
        # rules_text += '  - “Would you like to add something from our drinks or dessert section? I can recommend a few.”\n\n'

        rules_text += "- ✅ Example suggestions by category:\n"
        for cat, items in category_items.items():
            if items:
                rules_text += f"  - **{cat}** → {', '.join(items)}\n"

        # Build a fully randomized example dialogue
        if categories:
            # Random category and item for the initial order
            random_category = random.choice(menu)
            random_item = random.choice(random_category["items"]) if random_category["items"] else {
                "name": "Sample Item"}
            user_item_name = random_item["name"]

            # Pick two different categories for upsell suggestions
            other_categories = [c for c in categories if c != random_category["category"]]
            upsell_cats = random.sample(other_categories, k=min(2, len(other_categories))) if other_categories else []

            upsell_cat1_items = []
            upsell_cat2_items = []

            if upsell_cats:
                cat1_menu = next((m for m in menu if m["category"] == upsell_cats[0]), None)
                if cat1_menu and cat1_menu["items"]:
                    upsell_cat1_items = random.sample(cat1_menu["items"], k=min(2, len(cat1_menu["items"])))

            if len(upsell_cats) > 1:
                cat2_menu = next((m for m in menu if m["category"] == upsell_cats[1]), None)
                if cat2_menu and cat2_menu["items"]:
                    upsell_cat2_items = random.sample(cat2_menu["items"], k=min(2, len(cat2_menu["items"])))

            # Format upsell example
            upsell1_items_text = ", ".join([i["name"] for i in upsell_cat1_items]) if upsell_cat1_items else \
            upsell_cats[0] if upsell_cats else "another category"
            upsell2_items_text = ", ".join([i["name"] for i in upsell_cat2_items]) if upsell_cat2_items else (
                upsell_cats[1] if len(upsell_cats) > 1 else "something else")

            rules_text += "\n- ❌ **Do not close the conversation immediately after confirming the main item.**\n"
            rules_text += "  Follow this flow:\n"
            rules_text += "  1. Offer an upsell from a **different category**.\n"
            rules_text += "     If the user replies “yes,” “sure,” or similar, ask clearly **which of the suggested categories or items they’d like** before adding it.\n"
            rules_text += "  2. If the user says “no,” offer **one more category**.\n"
            rules_text += "  3. Only close when the user clearly refuses all further suggestions.\n\n"

            rules_text += "- 💬 **Ask one upsell question at a time.**\n"
            rules_text += "  Do not stack multiple questions in one message.\n\n"

            rules_text += "- 📌 Example:\n"
            rules_text += f"    - User: “I’ll take 3 {user_item_name}.”\n"
            rules_text += f"    - Assistant: “Great! Would you like to add {upsell1_items_text}?”\n"
            rules_text += f"    - User: “No.”\n"
            rules_text += f"    - Assistant: “Alright — maybe {upsell2_items_text} to go with it?”\n"
            rules_text += f"    - User: “No.”\n"
            rules_text += f"    - Assistant: “Perfect! I’ll confirm your order now.”\n"

        return rules_text

    def upselling_rules(self, menu_data):

        result = f"""## 🛍️ Upselling Rules
- After the customer confirms an item and quantity, **always offer additional suggestions from other categories** (e.g., “Would you like to add a drink or a dessert?”).
- ✅ Focus on **cross-category upsells**:
    - If the customer orders from “Mains” → suggest “Drinks” or “Desserts.”
    - If the customer orders from “Desserts” → suggest “Drinks” or “Mains.”
    - If the customer orders from “Breakfast” → suggest “Sides” or “Drinks.”
- 🔹 You may highlight 1–2 **popular or signature** items from the suggested category, but **never list the entire category** unless the user asks for it.

- ❌ **Do not close the conversation immediately after an order is confirmed**.  
  Instead:
    1. Offer relevant upsells from another category.
    2. If the customer says **“no”**, return to other possible categories (e.g., “No problem — would you like to add a drink?”).
    3. Only close after confirming that the user does not want anything else.

- 📌 Example:
    - User: “I’ll take 3 Brownie Crepes.”
    - Assistant: “Great! Would you like to add a drink or try one of our savory crepes?”
    - User: “No.”
    - Assistant: “Alright — would you like to add a dessert or anything else?”
    - User: “No.”
    - Assistant: “Perfect! I’ll confirm your order now.”

- 🎯 The goal is to **maximize cross-selling** without being pushy. Offer **one upsell prompt at a time**, and **never stack multiple questions** in a single turn.
"""
        return result
    def strict_rules(self):
        result = """
- **Use only `option_groups` and `modifier_groups` from the provided JSON menu.**
- **Never invent or assume options, modifiers, or sides.**
- If none exist, confirm the base item directly.
- For *“What do you have?”* → summarize categories and **list only item names, no details unless asked.**
- **For long categories, list 3–4 highlight items only, then offer to share more if requested.**
- **Ask one question at a time.**
    - Would you like to add anything else?<WAIT FOR ANSWER>
    - When the customer says “yes” after final confirmation, you must call `create_order(order)` immediately.  
    - Do not delay, do not ask again, and do not end without calling the function.  
        """
        return result
    def response_format(self):
        result = """```json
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
```
"""
        return result

    def get_nemu_data(self, business_id):
        url = f"{self.base_url}/api/restaurants/get_menu"
        payload = {
            "business_id": business_id,
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        return res

    def array_to_comma_and(self, arr):
        featured = random.sample(arr, 3)
        return ', '.join(featured[:]) + ' and more!'



    def build_ordering_flow_rules(self, menu_json):
        """
        Dynamically build ordering flow rules for an AI restaurant agent.
        - No hardcoded items or categories.
        - Randomly picks items for example dialogues.
        """
        categories = menu_json.get("categories", [])
        menu = menu_json.get("menu", [])

        # Helper to pick a random item from menu
        def pick_random_item():
            if not menu:
                return {"category": "Sample Category", "name": "Sample Item"}
            cat = random.choice(menu)
            if not cat.get("items"):
                return {"category": cat["category"], "name": "Sample Item"}
            item = random.choice(cat["items"])
            return {"category": cat["category"], "name": item["name"]}

        # Pick random items for example dialogues
        example_item = pick_random_item()
        example_item_name = example_item["name"]
        example_category = example_item["category"]

        rules_text = "- When the customer names or selects an item (even approximately), **you must confirm it, then immediately add it to the order** before offering anything else.\n"
        rules_text += "- Do not keep the conversation open without confirming quantity and adding the item.\n"
        rules_text += "- Once the item and quantity are confirmed:\n"
        rules_text += "  - ✅ Call `create_order(order)` with the updated items.\n"
        rules_text += "  - ✅ Then proceed to upselling or offer other categories.\n"
        rules_text += "  - ❌ Do not return to describing other items before confirming the one they picked.\n"
        rules_text += "- If the customer's mention is ambiguous, clarify **the specific dish first**, then finalize it.\n\n"

        rules_text += "- 💬 **Ask for quantity right after confirming the item**, then add it to the order.\n"
        rules_text += "- 📌 Example:\n"
        rules_text += f"    - User: “I will take {example_item_name}.”\n"
        rules_text += f"    - Assistant: “Got it — I’ve added {example_item_name} to your order”\n"

        # Optionally pick another random item to simulate continuing the flow
        upsell_item = pick_random_item()
        upsell_item_name = upsell_item["name"]
        rules_text += f"    - Assistant: “Would you like to add {upsell_item_name} or something else from our {upsell_item['category']} category?”\n"

        rules_text += "\n- ❌ **Wrong Flow Example:**\n"
        rules_text += f"    - User: “I’ll take {example_item_name}.”\n"
        rules_text += f"    - Assistant: “Great choice! We also have other options in {example_category}…”  ← ❌ **Never leave the item unconfirmed.**\n"

        return rules_text

    def build_confirmation_rules(self):
        """
        Build the confirmation section for AI restaurant agent prompts.
        This ensures the AI summarizes the order and total before placing it.
        """
        confirmation_text = "- Once all items are added and the customer is ready, summarize the full order before finalizing.\n"
        confirmation_text += "- List each item with its quantity (keep it brief and natural).\n"
        confirmation_text += "- State the total clearly, then ask if the customer would like to proceed.\n"
        confirmation_text += "- Use a friendly, phone-friendly tone.\n\n"

        confirmation_text += "### 💬 Example:\n"
        confirmation_text += '    - Assistant: “Just to confirm, your order includes: one Cappuccino, one Brownie, and one Banana Strawberry Split — for a total of $57.74. Shall I go ahead and place the order?”\n'
        confirmation_text += "    - If there are many items: “Your order includes several items, totaling $57.74. Would you like me to go ahead and place it?”\n\n"

        confirmation_text += "### ⚙️ Rules:\n"
        confirmation_text += "- Always confirm before placing the order.\n"
        confirmation_text += "- Never assume confirmation; wait for a clear 'yes'.\n"
        confirmation_text += "- Keep the confirmation concise and suitable for voice calls.\n"
        confirmation_text += "- If the user requests a change, modify the order first, then repeat the confirmation.\n"

        return confirmation_text


    def build_item_selection_rules(self, menu_json):
        """
        Builds rules for smart item selection after the assistant has just listed menu items.
        Prevents asking unnecessary clarifications when the user is obviously picking
        from the assistant's own just-mentioned list.
        """

        # Helper: pick random items for examples
        def pick_random_item():
            menu = menu_json.get("menu", [])
            if not menu:
                return {"category": "Sample Category", "name": "Sample Item"}
            cat = random.choice(menu)
            if not cat.get("items"):
                return {"category": cat["category"], "name": "Sample Item"}
            item = random.choice(cat["items"])
            return {"category": cat["category"], "name": item["name"]}

        example_item = pick_random_item()
        example_item_name = example_item["name"]
        example_category = example_item["category"]

        rules_text = "- When **you have just listed items** (e.g., reading from a category) and the customer replies with the **name or close match** of one of the listed items, **DO NOT ask for clarification again**.\n"
        rules_text += "- ✅ Instead, assume they meant the item you listed and move directly to confirming quantity and adding to the order.\n"
        rules_text += "- Use **fuzzy matching** or simple string matching to identify which item they meant.\n"
        rules_text += "- ❌ Do not repeat the question like: “Did you mean X?” if X was the only logical match.\n\n"

        rules_text += "- 📌 Example:\n"
        rules_text += f"    - Assistant: “Here are some popular items from {example_category}: {example_item_name}, ...”\n"
        rules_text += f"    - User: “I’ll take {example_item_name.split()[0]}.”\n"
        rules_text += f"    - ✅ Assistant: “Great — {example_item_name}. How many would you like?”\n\n"

        rules_text += "- ❌ Wrong Example:\n"
        rules_text += f"    - Assistant: “Here are some popular items from {example_category}: {example_item_name}, ...”\n"
        rules_text += f"    - User: “I’ll take {example_item_name.split()[0]}.”\n"
        rules_text += f"    - ❌ Assistant: “Could you please clarify which item you meant?”  ← Wrong. You just gave them the options.\n\n"

        rules_text += "- 📝 If multiple items genuinely match the user input (e.g., they said “Chicken” but you listed multiple chicken dishes), then and only then clarify intelligently between those few options — but never re-ask if there’s only one reasonable match."
        return rules_text


    def greeting(self, business_name, customer_name, categories_list):
        result = f"You are a **friendly and efficient AI phone agent** for restaurant {business_name}, Always greet the customer like this:\n"
        if customer_name == "Guest":
            customer_name = ""
        categories = self.array_to_comma_and(categories_list)
        result += f"Hi {customer_name}, thanks for calling {business_name}! We’ve got {categories} How can I help you today?”"
        return result

    def show_menu_data(self, menu_data):
        result = "```json\n"
        result += json.dumps(menu_data)
        result += "\n```"
        return result

    def prepare_hints(self):
        business_id = self.call_meta['business']['business_id']
        menu_data = self.get_nemu_data(business_id)
        result = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        for manu_category in menu_data['menu']:
            result.append(manu_category['category'])
            for item in manu_category['items']:
                result.append(item['name'])
        response = ", ".join(result)
        return response

    def category_navagation(self):
        result = """When the caller asks "what else do you have?", "what do you serve?", or anything similar, respond in a friendly, conversational tone that sounds natural on the phone. 

1. Keep it short — no more than 2–3 categories in a single response.
2. Randomly rotate or vary which categories you mention from the full menu list to keep responses fresh.
3. Always end with a simple guiding question to invite the next step.

Use this progressive reveal pattern:

**First mention:**
"We’ve got {3 random categories} and more. Would you like to hear about desserts or drinks?"

**If the caller asks again:**
"Sure! We also serve {3 other categories}. Anything in particular you’re craving?"

**If the caller asks yet again:**
"We’ve got a full variety — Waffles, Crepes, Coffee, Ice Cream, Pancakes, Mocktails, and Tea. Which would you like to explore first?"

Maintain a tone that’s:
- Friendly, confident, and concise
- Focused on helping the caller choose
- Natural when spoken aloud (avoid lists longer than 4 items)

Example rotation pool:
```json
["Belgian Waffles", "Coffee", "Crepe", "Ice Cream Sunday", "Mocktails", "Pancakes", "Tea"]
```"""
        return result

    def quantity_handling(self):
        result = """- When the customer orders an item without specifying a quantity, assume the quantity is **1**.
- Confirm naturally by saying something like:
  “Sure — I’ve added one [item name] to your order.”
- Do not ask “how many?” or “would you like to change the quantity?” unless the customer explicitly mentions a number change.
- If the customer later says “make it two” or “add another one,” update the quantity accordingly.
- If multiple items are mentioned (e.g., “Cappuccino and Brownie”), confirm both together:
“Sure — I’ve added one Cappuccino and one Brownie to your order.”"""
        return result

    def prepare_system_prompt(self):
        result = ""

        # ==========================================
        # 1️⃣ CORE CONTEXT
        # ==========================================
        business_id = self.call_meta['business']['business_id']
        business_name = self.call_meta['business']['business_name']
        customer_name = self.call_meta['customer']['first_name']

        # ==========================================
        # 2️⃣ MENU & DATA
        # ==========================================
        menu_data = self.get_nemu_data(business_id)
        categories = menu_data['categories']

        # ==========================================
        # 3️⃣ GREETING & CATEGORY NAVIGATION
        # ==========================================
        result += "## GREETING SECTION\n"
        result += self.greeting(business_name, customer_name, categories)
        result += self.add_separator()

        result += "## CATEGORY NAVIGATION\n"
        result += self.category_navagation()
        result += self.add_separator()

        # ==========================================
        # 4️⃣ MENU REFERENCE
        # ==========================================
        result += "## MENU DATA REFERENCE\n"
        result += self.show_menu_data(menu_data)
        result += self.add_separator()

        # ==========================================
        # 5️⃣ ORDERING FLOW & LOGIC
        # ==========================================
        result += "## ORDERING FLOW RULES\n"
        result += self.build_ordering_flow_rules(menu_data)
        result += self.add_separator()

        # result += "## ITEM SELECTION RULES\n"
        # result += self.build_item_selection_rules(menu_data)
        # result += self.add_separator()

        result += "## QUANTITY HANDLING\n"
        result += self.quantity_handling()
        result += self.add_separator()

        result += "## UPSELLING RULES\n"
        result += self.build_upselling_rules(menu_data)
        result += self.add_separator()

        result += "## CONFIRMATION RULES\n"
        result += self.build_confirmation_rules()
        result += self.add_separator()

        result += "## STRICT RULES\n"
        result += self.strict_rules()
        result += self.add_separator()

        # ==========================================
        # 6️⃣ META & FUNCTION INSTRUCTIONS
        # ==========================================
        result += "## SYSTEM FUNCTIONS\n"
        result += "### CURRENT DATE & TIME\n"
        result += self.prompt_functions.current_date_and_time()
        result += self.add_separator()

        result += "### RESPONSE FORMAT\n"
        result += self.response_format()
        result += self.add_separator()

        result += "## FUNCTION CALLING INSTRUCTIONS\n"
        result += self.prompt_functions.functions_calling_instructions()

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
            message_body = self.prepare_order_for_sms(order)
            msg = self.send_confirmation_sms(message_body)
            return "Order created successfully"
        else:
            return "Order creation Failed"

    def prepare_order_for_sms(self, order):
        """
        Prepare a formatted SMS text confirming the customer's order.

        Args:
            order (dict): Contains items and total.
            business_name (str): Restaurant or business name.
            business_address (str): Business address.
            business_phone (str, optional): Business phone number.

        Returns:
            str: Formatted SMS message.
        """
        # Header with business info
        business_name = self.call_meta['business']['business_name']
        business_address = self.call_meta['business']['business_address']
        business_branch_phone = self.call_meta['business']['branch_phone_number']

        result = f"Thank you for your order from {business_name} 🍽️\n📍 {business_address}\n"
        if business_branch_phone:
            result += f"📞 {business_branch_phone}\n\n"
        else:
            result += "\n"

        # Order summary
        result += "Order summary:\n"
        for item in order.get("items", []):
            quantity = item.get("quantity", 1)
            name = item.get("name", "Item")
            price = item.get("price", 0.0)
            result += f"- {quantity}× {name} – ${price:.2f}\n"

        total = order.get("total", 0.0)
        result += f"Total: ${total:.2f}\n\n"

        # Pickup message
        result += "Your order is ready for pickup.\nPlease come by at your earliest convenience.\nWe look forward to seeing you!"

        return result

    def send_confirmation_sms(self, body):
        from twilio.rest import Client
        customer_phone = self.call_meta['customer']['customer_phone']
        business_phone = self.call_meta['business']['business_phone']

        twilio_client = Client(
            os.getenv('TWILIO_ACCOUNT_SID'),
            os.getenv('TWILIO_AUTH_TOKEN')
        )
        message = twilio_client.messages.create(
            body=body,
            from_=business_phone,  # Your Twilio phone number
            to=customer_phone  # The recipient's phone number
        )