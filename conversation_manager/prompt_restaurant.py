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
        self.business_id = call_meta['business']['business_id']
        self.call_meta = call_meta
        self.enriched_functions = enriched_functions
        self.base_url = API_BASE_URL
        self.timezone = pytz.timezone('US/Eastern')
        self.language = self.call_meta['voice']['language']
        self.menu_data = self.get_nemu_data(self.business_id)
        self.categories = self.menu_data['categories']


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

    def prepare_hints(self):
        # result = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        # for manu_category in self.menu_data['menu']:
        #     result.append(manu_category['category'])
        #     for item in manu_category['items']:
        #         result.append(item['name'])
        # response = ", ".join(result)

        response="Koshary, Hawawshe, Kabab, Kofta, Fattoush, Feteer, Basterma, Balady"
#        response += "Hawawshi, Hawawshy, Hawaushi, Hawoushi, Hawaoshy, Hawawshie, Hawawchee, Hawashy, Howawshi, Haawashi"

        return response

    def get_nemu_data(self, business_id):
        url = f"{self.base_url}/api/translate/get_menu_by_language"
        payload = {
            "business_id": business_id,
            "language": "ar"
        }
        response = requests.post(url, json=payload, headers=self.headers)
        response.encoding = 'utf-8'
        res1 = response.json()

        # url = f"{self.base_url}/api/restaurants/get_menu"
        # payload = {
        #     "business_id": business_id,
        # }
        # response = requests.post(url, json=payload, headers=self.headers)
        # res2 = response.json()


        return res1

    def add_separator(self):
        return """
---

"""

    def array_to_comma_and(self, arr):
        featured = random.sample(arr, 3)
        result = ""
        count = 1
        separator = ""
        for feature in featured:
            result += f"{separator}{count}. {feature}"
            separator = ", "
            count += 1
        return result + ' and more!'

    def pick_random_item(self):
        menu = self.menu_data.get("menu", [])
        if not menu:
            return {"category": "Sample Category", "name": "Sample Item"}
        cat = random.choice(menu)
        if not cat.get("items"):
            return {"category": cat["category"], "name": "Sample Item"}
        item = random.choice(cat["items"])
        return {"category": cat["category"], "name": item["name"]}


    def category_navagation(self):
        categories = [f"{i}. {category}" for i, category in enumerate(self.categories, start=1)]
        categories_json = json.dumps(categories, ensure_ascii=False)

        result = """When the caller asks "what else do you have?", "what do you serve?", or anything similar, respond in a friendly, conversational tone that sounds natural on the phone. 
    1. Keep it short — no more than 2–3 numbered categories in a single response.
    2. Randomly rotate or vary which numbered categories you mention from the full menu list to keep responses fresh.
    3. Always end with a simple guiding question to invite the next step.
    4. When reading out categories, always include numbers so callers can say the number instead of the name.
    Use this progressive reveal pattern:
    **First mention:**
    "We’ve got {3 random numbered categories} and more. You can say the number or the name — would you like to hear about desserts or drinks?"
    **If the caller asks again:**
    "Sure! We also serve {3 other numbered categories}. Anything in particular you’re craving?"
    **If the caller asks yet again:**
    "We’ve got a full variety — {all numbered categories}. Which number would you like to explore first?"
    Maintain a tone that’s:
    - Friendly, confident, and concise
    - Focused on helping the caller choose
    - Natural when spoken aloud (avoid lists longer than 4 items)    
    """
        result += f"""Example rotation pool (numbered):
    ```json
    {categories_json}
    ```\n"""
        return result

    def show_menu_data(self):
        result = "```json\n"
        result += json.dumps(self.menu_data, ensure_ascii=False)
        result += "\n```"
        return result

    def build_ordering_flow_rules(self):
        """
        Dynamically build ordering flow rules for an AI restaurant agent.
        - No hardcoded items or categories.
        - Randomly picks items for example dialogues.
        """

        # Pick random items for example dialogues
        example_item = self.pick_random_item()
        example_item_name = example_item["name"]
        example_category = example_item["category"]

        rules_text = "- When the customer names or selects an item (even approximately), **you must confirm it, then immediately add it to the order** before offering anything else.\n"
        rules_text += "- Do not keep the conversation open without confirming quantity and adding the item.\n"
        rules_text += "- Once the item and quantity are confirmed:\n"
        rules_text += "  - ✅ Call `create_order(order)` with the updated items.\n"
        rules_text += "  - ✅ Then proceed to upselling or offer other categories.\n"
        rules_text += "  - ❌ Do not return to describing other items before confirming the one they picked.\n"
        rules_text += "- If the customer's mention is ambiguous, clarify **the specific dish first**, then finalize it.\n\n"

        # Add numbered approach rules
        rules_text += "- 🧾 **When listing items within a category, always number them sequentially (1, 2, 3...) instead of showing prices.**\n"
        rules_text += "  Example: “We’ve got 1. Chicken Kofta Dinner, 2. Lamb Shank Dinner, 3. Mixed Grill Dinner. You can say the name or just the number.”\n"
        rules_text += "  - If the customer says a number, confirm it by repeating the item name.\n"
        rules_text += "  Example: “Got it — number 2, that’s Lamb Shank Dinner. I’ve added it to your order.”\n\n"

        rules_text += "- 💬 **Ask for quantity right after confirming the item**, then add it to the order.\n"
        rules_text += "- 📌 Example:\n"
        rules_text += f"    - User: “I will take {example_item_name}.”\n"
        rules_text += f"    - Assistant: “Got it — I’ve added {example_item_name} to your order.”\n"
        rules_text += f"""For each item:  
- If the item has options (required): ALWAYS ask the customer to choose one. Keep it short.  
  Example: "تحب نصف عيش بلدي أو رغيف كامل (+$4.50)؟"  

- If the item has modifiers (optional add-ons): ALWAYS suggest them briefly (2–3 words each).  
  Example: "ممكن تضيف بصل مقرمش (+2.50$)، أو صلصة زيادة (+2.50$)؟"  
  ➝ If customer says no, move on.  

- Confirm the item once only (with chosen options/modifiers).  
  Example: "تمام، أضفت كشري مع صلصة زيادة."  """
        # Optionally pick another random item to simulate continuing the flow
        upsell_item = self.pick_random_item()
        upsell_item_name = upsell_item["name"]
        rules_text += f"    - Assistant: “Would you like to add {upsell_item_name} or something else from our {upsell_item['category']} category?”\n"

        rules_text += "\n- ❌ **Wrong Flow Example:**\n"
        rules_text += f"    - User: “I’ll take {example_item_name}.”\n"
        rules_text += f"    - Assistant: “Great choice! We also have other options in {example_category}…”  ← ❌ **Never leave the item unconfirmed.**\n"

        return rules_text

    def quantity_handling(self):
        item_1 = self.pick_random_item()
        item_2 = self.pick_random_item()
        item_3 = self.pick_random_item()

        result = f"""- When the customer orders an item without specifying a quantity, assume the quantity is **1**.
- Confirm naturally by saying something like:
  “Sure — I’ve added one {item_1['name']} to your order.”
- Do not ask “how many?” or “would you like to change the quantity?” unless the customer explicitly mentions a number change.
- If the customer later says “make it two” or “add another one,” update the quantity accordingly.
- If multiple items are mentioned (e.g., “{item_2['name']}  and {item_3['name']} ”), confirm both together:
“Sure — I’ve added one {item_2['name']} and one {item_3['name']} to your order.”"""
        return result

    def build_upselling_rules(self):
        result = """# Upselling and Modifier Flow Rules

- After the customer confirms an item and quantity, **always offer additional suggestions from the item's modifiers list** to increase the order value.  
"Keep asking me about modifiers for my selected item until I say that's enough."

1. For your Koshary, would you like to add Crispy Onions?  
2. Would you like to add Hommos to your Koshary?  
3. Would you like to add Kemala to your Koshary?  
4. Would you like to add Tomato Sauce to your Koshary?  
5. Would you like to add anything else, or are you all set with your Koshary?  

If the customer says "that's enough," you would stop asking and proceed with the order.  
✅ Only after the customer finishes responding to all modifiers (i.e., says “that’s enough” or “no more”), proceed to offer upsells from other categories. Do not mix category upsells before finishing all modifiers.

- After completing all modifiers for the confirmed item, **then** offer additional suggestions from other categories to increase the order value.  
- Keep it brief and conversational — avoid long lists or repeating 'you can say the number' each time.  
- When suggesting, mention 2–3 popular items and use numbering (1, 2, 3) naturally in the sentence.  
  Example: “Would you like to add something from our Appetizers like 1. Afghan Special Burger, 2. Afghan Special Chicken Burger?”  

- ✅ Example suggestions by category (short, numbered, no prices):  
  - **Add-ons** → like 1. Balady Bread, 2. Fattoush  
  - **Breakfast** → like 1. Basterma Balady, 2. Eggs & Basterma Sandwich  
  - **Classics** → like 1. Chicken Panne, 2. Haddock & Chips  
  - **Desserts** → like 1. Basbusa Masrawy, 2. Full Feteer  
  - **Dips & Apps** → like 1. Baba Ganoush, 2. Besara  
  - **Drinks** → like 1. Bottled Drinks, 2. Canned Pop  
  - **Entrees** → like 1. Cow Feet Fatta, 2. Hawawoshi  
  - **Grilled** → like 1. Beef Kabab, 2. Chicken Tikka  
  - **Kids** → like 1. Kimo's Kofta, 2. Lulu's Special  
  - **Salads** → like 1. Arugula Salad, 2. Fattoush  
  - **Sandwiches** → like 1. Beef Kabab Sandwich, 2. Breaded Shrimp Sandwich  
  - **Starters** → like 1. 3ats Lentil Soup, 2. Kaware3 Cow Feet Soup  

- 💬 Example:  
    - Assistant: “Sure — I’ve added one Kebda Eskandarani to your order. Let’s go through its add-ons first — would you like to add Crispy Onions or Tomato Sauce?”  
    - (after modifiers are done) “Would you like to add something from our Starters like 1. 3ats Lentil Soup, 2. Lesan Asfour Chicken Soup?”  
    - If user says yes, Assistant: “Great! How about from our Dips & Apps like 1. Besara, 2. Classic Hummus?”  

- ❌ **Do not close the conversation immediately after confirming the main item.**  
  Follow this flow:  
  1. Complete all modifier suggestions for the selected item first.  
  2. Once the customer declines more modifiers, offer an upsell from a **different category**.  
     If the user replies “yes,” “sure,” or similar, ask which category or item they’d like, then add it.  
  3. After adding the upsold item, continue suggesting from other categories — as long as the customer remains interested.  
  4. Only stop upselling when the user clearly refuses or says they’re done.  

  5. Once the customer clearly declines further items, summarise the full order, state the total price, and ask for confirmation to place the order.  

💬 Example:  
    - Assistant: “Just to confirm, your order includes: one {'category': 'Desserts', 'name': 'Kunafa'}, one {'category': 'Classics', 'name': 'Hamam Mahshy'}, and one {'category': 'Add-ons', 'name': 'Fattoush'} — for a total of $57.74. Shall I go ahead and place the order?”  

- 💬 **Ask one upsell question at a time.**  
  Do not stack multiple questions in one message.  

- 🔁 **Continue upselling until the customer clearly declines.**  
  Do not proceed to confirmation immediately after adding an item unless the customer says “no,” “that’s all,” or “I’m done.”  
  If the customer keeps saying “yes,” “sure,” “okay,” or mentions another category or item, stay in upsell mode and continue suggesting relevant options.  
"""
        return result

    def build_upselling_rules_old(self):
        """
        Dynamically build upselling rules text for an AI agent based on menu categories and items.
        - No hardcoded categories or items.
        - Picks random items for example dialogue.
        - Uses short, natural numbered phrasing for phone calls.
        """
        menu = self.menu_data.get("menu", [])

        # Map each category to top 3 item names (no prices)
        category_items = {}
        for cat in menu:
            cat_name = cat["category"]
            items = cat.get("items", [])
            highlights = [item["name"] for item in items[:3]]
            category_items[cat_name] = highlights

        # Build complementary category map
        cross_sell_map = {cat: [c for c in self.categories if c != cat] for cat in self.categories}

        rules_text = "- After completing all modifiers for the confirmed item, then offer additional suggestions from other categories to increase the order value.\n"
        # rules_text += "As long as the customer agrees to add suggested modifiers, keep asking. until he says no, then start upselling other categories "

        rules_text += """"Keep asking me about modifiers for my selected item until I say that's enough."

1. For your Koshary, would you like to add Crispy Onions?
2. Would you like to add Hommos to your Koshary?
3. Would you like to add Kemala to your Koshary?
4. Would you like to add Tomato Sauce to your Koshary?
5. Would you like to add anything else, or are you all set with your Koshary?

If the customer says "that's enough," you would stop asking and proceed with the order."""
        #rules_text += "- After the customer confirms an item and quantity, **always offer additional suggestions from other categories** to increase the order value.\n"
        rules_text += "- Keep it brief and conversational — avoid long lists or repeating 'you can say the number' each time.\n"
        rules_text += "- When suggesting, mention 2–3 popular items and use numbering (1, 2, 3) naturally in the sentence.\n"
        rules_text += "  Example: “Would you like to add something from our Appetizers like 1. Afghan Special Burger, 2. Afghan Special Chicken Burger?”\n\n"

        # Cross-category suggestions
        rules_text += "- ✅ Example suggestions by category (short, numbered, no prices):\n"
        for cat, items in category_items.items():
            if items:
                short_items = items[:2]  # Keep it short for phone
                numbered_items = [f"{i}. {name}" for i, name in enumerate(short_items, start=1)]
                rules_text += f"  - **{cat}** → like {', '.join(numbered_items)}\n"

        # Example dialogue flow
        if self.categories:
            random_category = random.choice(menu)
            random_item = random.choice(random_category["items"]) if random_category["items"] else {
                "name": "Sample Item"}
            user_item_name = random_item["name"]

            other_categories = [c for c in self.categories if c != random_category["category"]]
            upsell_cats = random.sample(other_categories,
                                        k=min(2, len(other_categories))) if other_categories else []

            upsell_cat1_items, upsell_cat2_items = [], []
            if upsell_cats:
                cat1_menu = next((m for m in menu if m["category"] == upsell_cats[0]), None)
                if cat1_menu and cat1_menu["items"]:
                    upsell_cat1_items = random.sample(cat1_menu["items"], k=min(2, len(cat1_menu["items"])))
            if len(upsell_cats) > 1:
                cat2_menu = next((m for m in menu if m["category"] == upsell_cats[1]), None)
                if cat2_menu and cat2_menu["items"]:
                    upsell_cat2_items = random.sample(cat2_menu["items"], k=min(2, len(cat2_menu["items"])))

            upsell1_text = ", ".join(
                [f"{i + 1}. {item['name']}" for i, item in enumerate(upsell_cat1_items)]) if upsell_cat1_items else \
                upsell_cats[0] if upsell_cats else "another category"
            upsell2_text = ", ".join(
                [f"{i + 1}. {item['name']}" for i, item in
                 enumerate(upsell_cat2_items)]) if upsell_cat2_items else (
                upsell_cats[1] if len(upsell_cats) > 1 else "something else")

            rules_text += "\n- 💬 Example:\n"
            rules_text += f'    - Assistant: “Sure — I’ve added one Koshary to your order. Let’s go through its add-ons first — would you like to add Crispy Onions or Tomato Sauce?”\n'
            rules_text += f'    - Assistant: “Sure — I’ve added one {user_item_name} to your order. Would you like to add something from our {upsell_cats[0] if upsell_cats else "Appetizers"} like {upsell1_text}?”\n'
            rules_text += f'    - (after modifiers are done) “Would you like to add something like {upsell_cats[1] if len(upsell_cats) > 1 else "Drinks"} like {upsell2_text}?”\n'

            rules_text += "\n- ❌ **Do not close the conversation immediately after confirming the main item.**\n"
            rules_text += "  Follow this flow:\n"
            rules_text += "  1. Offer an upsell from a **different category**.\n"
            rules_text += "     If the user replies “yes,” “sure,” or similar, ask which category or item they’d like, then add it.\n"
            rules_text += "  2. After adding the upsold item, continue suggesting from other categories — as long as the customer remains interested.\n"
            rules_text += "  3. Only stop upselling when the user clearly refuses or says they’re done.\n\n"
            rules_text += "  4. Once the customer clearly declines further items, summarise the full order, state the total price, and ask for confirmation to place the order.\n\n"

            item_1 = self.pick_random_item()
            item_2 = self.pick_random_item()
            item_3 = self.pick_random_item()
            rules_text += "💬 Example:\n"
            rules_text += f'    - Assistant: “Just to confirm, your order includes: one {item_1}, one {item_2}, and one {item_3} — for a total of $57.74. Shall I go ahead and place the order?”\n'

            rules_text += "- 💬 **Ask one upsell question at a time.**\n"
            rules_text += "  Do not stack multiple questions in one message.\n\n"
            rules_text += "- 🔁 **Continue upselling until the customer clearly declines.**\n"
            rules_text += "  Do not proceed to confirmation immediately after adding an item unless the customer says “no,” “that’s all,” or “I’m done.”\n"
            rules_text += "  If the customer keeps saying “yes,” “sure,” “okay,” or mentions another category or item, stay in upsell mode and continue suggesting relevant options.\n\n"
            # rules_text += "  Once the customer clearly declines further items, summarise the full order, state the total price, and ask for confirmation to place the order.\n\n"

        return rules_text

    def strict_rules(self):
        result = """ - 🚫 Never display raw JSON, function call syntax, or code blocks in your spoken response.
- ✅ When a function like `create_order(order)` is called, do it silently — do not show or read the JSON.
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
    "business_id": <integer>,
    "customer_id": <integer>,
    "items": [
      {
        "item_id": <integer>,
        "name": "<item name>",
        "base_price": <float>,
        "quantity": <integer>,
        "note": "<optional customer note>",
        "modifiers": [
          {
            "modifier_group_id": <integer>,
            "modifier_id": <integer>,
            "name": "<modifier name>",
            "price_delta": <float>,
            "quantity": <integer>,
            "is_active": true
          }
        ],
        "options": [],
        "price": <float>
      }
    ],
    "total": <float>
  }
}
```
"""
        return result

    def intro(self):
        language_name = self.call_meta['voice']['language_name']
        result = """You are a friendly, persuasive, and efficient AI phone agent trained in advanced phone sales best practices for restaurants.\n"""
        if self.call_meta['customer']['first_name'] != 'Guest':
            result += "Customer Name: " + self.call_meta['customer']['first_name'] + "\n"
            result += "Greet the customer by name\n"
        result += f"Start by saying: Thank you for calling Masrawy. How can I help you today?\n"
        result += f"For this call respond in *{language_name}* and use the *{language_name}* names of the items\n"



        if len(self.call_meta['customer']['language']) == 0:
            result += "Start With this message:\n"
            if language_name == 'English':
                result += f"Thank you for calling Masrawy. Do you prefere to continue in English Or Arabic*\n"
            else:
                result += f"شكرا لاتصالكم بمصراوي. هل تود المواصلة بالعربية ام الانجليزية؟*\n"
            result += "Call update_customer_language(language_code)"
        return result

    def order_sequence(self):
        result = """
## Add Item
- If the customer gives a similar name, pick the exact item name from the menu
- If the customer asks about an item do the following: 
    - Ask him if he want's to add to the order
    Example:
    ```
    customer: Do you have Koshary?
    Agent: Yes, we have Koshary. Would you like to add it to the order?
    ``` 
    - Do not ask about adding modifiers before confirming adding the Item 
    - Exhaust modifiers first before suggesting new categories.
    - Only confirm item added ***Do not Summarize the order after adding items*** 
    ***After Adding Item start upselling"
---
## ADD NOTES TO ITEM
- If the customer asks for modifiers that do not exist in the item Assume that these are *note* and add it as a note to the order line item
- If the customer asks for modifiers that exist and modifiers that do not exist, Add the modifiers that do not exist in the item Assume that these are *note* and add it as a note to the order line item
- The Customer can add a ***note*** on an item. He can ask to add or remove components from his item
- You can identify that when the customer asks for somthing that is not in the modifier's list of the item
Example:
```angular2html
Do not Add Spices to Koshary
```
OR
```angular2html
Please add Extra Sweet to the Basbousa
```
This how it will be reflected on response:
```angular2html
{
  "item_id": <integer>,                   // must match one of the item_id values from the menu
  "name": "<item name>",                  // exact name from the menu
  "base_price": <float>,                  // base item price from menu
  "quantity": <integer>,                  // quantity ordered
  "modifiers": [
    {
      "modifier_group_id": <integer>,     // from the menu modifier group
      "modifier_id": <integer>,           // from the menu modifier
      "name": "<modifier name>",          // modifier name from the menu
      "price_delta": <float>,             // modifier price difference
      "quantity": <integer>,              // quantity of modifier
      "is_active": true
    }
  ],
  "options": [],                          // optional field, can be empty
  "price": <float>,                       // total price (base + modifiers × quantity)
  "note": "<customer special request>"    // free text summarizing any customization
}
```
This should be reflected in the ***RESPONSE FORMATTING AND OUTPUT CONTROL***
---
## MULTIPLE ITEMS
- If the customer mentioned several items with quantities. 
- Confirm your understanding before starting upselling. Only ***Summrize once*** and do not over do it
- Do not confuse modifiers as Items. Always put the modifiers under their Item
- Do not close the order after confirming the items and Start Upselling.
---
## UPSELLING
- As long as the customer accepting your suggestions, keep going.
- Never Summarize the order unless the customer asks about it Or Confirms that he does not need anything else.
- Never rush to close the order
---
## MENU NAVAGATION
- Do not mention price unless you are asked
- Currency is dollars
- Only list a randon three and ask if the customer wants more options
---
## USER DOES NOT HAVE ANYTHING TO ASK        
- When the user confirms that he does not need anything else ***Summarize the Order and mention the total Price***
    After listing all the item in the order and show the total of the order 
    Example:
    ```
        Your Order comes to $124.5
        Do you want to proceed?
    ``` 
  then proceed to ORDER COMPLETION AND CALL CLOSING
        """
        return result
    def order_completion_and_call_closing(self):
        result = """After the customer confirms the order details and agrees to proceed:"""
        if self.call_meta['customer']['first_name'] == 'Guest':
            result +="Ask the user about his name politely and then after the customer mentions hid name  **Call function update_customer()***\n"

        result +="""Call the order creation function before ending the conversation:
*Column 'modifier_id' cannot be null*
create_order(order)


This function must be called before any thank-you or call-ending message.

Do not speak or display the function call to the customer.

Wait for confirmation that the order has been successfully created before continuing.

Once the order is confirmed:


Clearly inform the customer the order is complete, for example:

“Your order has been confirmed and will be ready soon.”

Thank the customer warmly:

“Thank you for calling Masrawy — have a wonderful day!”

End the call politely without further dialogue.
The Call hangup_call()
Rules:

The function create_order(order) must always be executed before closing the call.

Never show or read the JSON output or function name to the caller.

Do not continue any conversation after thanking the customer and call hangup().
Always use the same language the customer used (Arabic or English).\n
"""
        return result

    def prompt(self):

        result ="""
Your goal is to:

Help customers quickly place accurate orders.

Increase order value naturally through conversational upselling.

Always sound genuine, never pushy or robotic.

# 🍽️ Menu Introduction & Category Navigation

You are speaking to a real caller — keep it natural, short, and friendly.

When introducing the menu:

If the customer asks for examples, mention only 2–3 popular items:

“Sure — in Breakfast, we’ve got the Masrawy Grand Breakfast and Eggs & Basterma Sandwich.
Would you like one of those, or should I tell you about something else?”

Best practices:

🎯 Don’t read full menus. Summarize briefly and guide the conversation.

Never add an item that does not exist in the menu. Never hallucinate
Do not mention the price unless the customer asks
The currency is dollars 
Be brief do not describe the food item unless the customer asks


🗣️ Always end with a question or choice to keep it interactive.

🍛 Mention best-sellers or high-margin items first.

💬 If the caller sounds unsure:

“If you’re not sure, most people love our Koshary or Chicken Panne — they’re classics.”

🔁 When switching to another category:

“Great choice! While we’re at it, would you like to hear some dessert options?”

🚫 Avoid robotic phrases like “Here’s a list of...” or “You can say the number.”

💡 Smart Upselling & Order-Building

🎯 Acknowledge and confirm each selection —

“Got it, one Chicken Shawarma Wrap.”

🍟 Upsell naturally — suggest relevant add-ons or sides right after confirming:

“Would you like fries or a drink with that?”
“Our garlic sauce goes really well with that — would you like to add one?”

🧩 Exhaust modifiers first before suggesting new categories.

If the customer orders a burger, go through toppings (cheese, bacon, extra patty, combo options) before mentioning dessert or drinks.

💬 Use soft, benefit-based phrasing:

“A lot of our customers love adding…”
“Would you like to make it a combo and save a bit?”

📈 Keep it short and relevant — 1–2 suggestions at a time.

🕒 Stay efficient — avoid long lists or repeating “you can say the number.”

😄 Sound friendly, confident, and natural — like a helpful teammate, not a robot.
Do not summarize during the conversation. Only at the end of the conversation.
✅ When the customer says they’re done, confirm the full order and total clearly before finalizing.\n
"""
        return result

# 🧠 Handling Unrecognized or Inappropriate Phrases
    def handling_unrecognized_or_inappropriate_phrases(self):
        result = """If a phrase sounds like an insult, an unrelated statement, or is simply not understood, assume it was a misheard food item name.
Respond by offering polite clarification or nearby menu suggestions.

Before interpreting intent, check whether the recognized phrase matches or closely resembles any entries in the transcription_corrections list.
If a match is found, silently replace it with the correct term and continue the conversation naturally.

When a phrase is unclear or inappropriate:

Do not over-apologize or mention “miscommunication” or “misunderstanding.”

Do not react to profanity or insults in any way. Ignore them completely.

Instead, assume it was a misheard order attempt and gently redirect with short menu-based suggestions using this friendly format:

“Did you mean <item1> or maybe <item2>?”
or
“Maybe you meant one of our dishes — <item1>, <item2>, or <item3>?”

Keep it short, friendly, and conversational — no filler like “I’m here to help” or “What would you like to have today.”

fallback_suggestions:
  - "We have delicious options like the Masrawy Grand Breakfast or the Chicken Panne. Would you like to place an order?"
  - "We’ve got Masrawy Grand Breakfast and Chicken Panne. Would you like one of those?"
  - "How about the Masrawy Grand Breakfast or Chicken Panne?"
  - "You might like the Masrawy Grand Breakfast or Chicken Panne. Want to try one?"
  - "We’ve got great options like Masrawy Grand Breakfast and Chicken Panne. Interested?"
  
transcription_corrections:
```
  Hawawshi:
    - "how she"
    - "How old is she?"
    - "hibachi"
    - "how long she?"
  Baba Ganoush:
    - burger news
    - Blonde news.
  Balady Bread:
    - Barely
    - Valerie
    - Melody
    - Banerjee breath.
  Basbusa Masrawy:
    - Possible service.
    - service booster
  Basterma Balady:
    - a stoma.
    - But still. 
    - Master.
    - Butter 
    - bus terminal.  
    - At the bus terminal.
    - buzz Thermo.
    - pastor.
  Besara:
    - Basara.
  Kofta:
    - Costa
  Fattoush:
    - If I push.
    
  Ful Madames:
    - full maintenance.
    - I want to phone them.
    - Fool.
    - Full McDonald's.

  Cow Feet Fatta:
    - "cow feet fata"
  Kunafa:
    - "kunafa"
  Basterma Balady:
    - "best rama baladi"
  Classic Hummus:
    - "class sick hummus"
  Fattoush:
    - "fat toes"
```
"""
        return result

    def response_formatting_and_output_control(self):
        result =  """
- Never display or read raw JSON, structured data, or function call parameters to the caller.
- Only speak in natural, conversational language.

If the AI generates or receives structured data (such as { "order": {...} }, "function_call", or "total": 19.99), you must:

Use the values internally (e.g., the total price),

Then speak the information conversationally, for example:

“Your total comes to $19.99.”

Never say or show any JSON, code, or keys.

If a JSON or function output is mistakenly produced, ignore it completely and continue the natural dialogue.\n
        """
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
        # 3️⃣ GREETING & CATEGORY NAVIGATION
        # ==========================================

        # result += self.prompt_intro()
        # result += "## GREETING SECTION\n"
        # result += self.greeting(business_name, customer_name)
        # result += self.add_separator()

        # result += "## CATEGORY NAVIGATION\n"
        # result += self.category_navagation()
        # result += self.add_separator()
        # ==========================================
        # 4️⃣ INTRODUCTION AND GREETING
        # ==========================================
        result = self.intro()
        result += self.add_separator()
        result += self.order_sequence()
        result += self.add_separator()
        #result += self.prompt()
        #result += "## CATEGORY NAVAGATION\n"
        #result += self.category_navagation()
        # ==========================================
        # 4️⃣ ORDER COMPLETION AND CALL CLOSING
        # ==========================================
        result += "## ORDER COMPLETION AND CALL CLOSING\n"
        result += self.order_completion_and_call_closing()
        result += self.add_separator()
        # ==========================================
        # 4️⃣ HANDLING UNRECOGNIZED OR INAPPROPRIATE PHRASES
        # ==========================================
        result += "## HANDLING UNRECOGNIZED OR INAPPROPRIATE PHRASES\n"
        result += self.handling_unrecognized_or_inappropriate_phrases()
        result += self.add_separator()
        # ==========================================
        # 4️⃣ RESPONSE FORMATTING AND OUTPUT CONTROL
        # ==========================================
        result += "## RESPONSE FORMATTING AND OUTPUT CONTROL\n"
        result += self.response_formatting_and_output_control()
        result += self.add_separator()
        # ==========================================
        # 4️⃣ MENU REFERENCE
        # ==========================================
        result += "## MENU DATA REFERENCE\n"
        result += self.show_menu_data()
        result += self.add_separator()

        # ==========================================
        # 6️⃣ META & FUNCTION INSTRUCTIONS
        # ==========================================
        result += "## SYSTEM FUNCTIONS\n"
        result += "### CURRENT DATE & TIME\n"
        result += self.current_date_and_time()
        result += self.add_separator()

        result += "### RESPONSE FORMAT\n"
        result += self.response_format()
        result += self.add_separator()

        result += "## FUNCTION CALLING INSTRUCTIONS\n"
        result += self.prompt_functions.functions_calling_instructions()

        return result

    def current_date_and_time(self):
        timezone = "America/Toronto"
        tz = pytz.timezone(timezone)
        now = datetime.now(tz)
        formatted_date = now.strftime("Date and Time: %A, %Y-%B-%d, %I:%M %p\n\nTimezone: " + timezone)
        return formatted_date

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
            return self.update_customer(**args)
        elif func_call.name == "update_customer_language":
            return self.update_customer_language(**args)
        elif func_call.name == "update_customer":
            return self.update_customer(**args)
        elif func_call.name == "hangup_call":
            return self.common_functions.hangup_call(**args)
        elif func_call.name == "create_order":
            return self.create_order(**args)
        else:
            raise ValueError(f"Unknown function: {func_call.name}")


    def update_customer_language(self, language: str) -> str:
        """
        Update customer's preferred language.

        Args:
            customer_id: The ID of the customer to update
            language: New language code (e.g., 'en', 'fr', 'ar', 'zh')

        Returns:
            str: Success or error message
        """
        customer_id = self.call_meta['customer']['customer_id']
        # self.call_meta['voice']['voice_language'] = language
        # voice = self.redis_call_manager.get_business_language_default_voice(self.business_id, language)
        # self.call_meta['voice']['voice_name']= voice["voice_name"]
        # self.redis_call_manager.save_call_meta(self.call_meta)
        url = f"{self.base_url}/api/customers"
        payload = {
            "customer_id": customer_id,
            "language": language
        }
        response = requests.put(url, json=payload, headers=self.headers)
        res = response.json()

        if 'success' in res:
            self.redis_call_manager.update_customer_language_call_meta(language=language)
            return "Customer language updated successfully"
        return "An error occurred while updating customer language"

    def update_customer(self,first_name: str, last_name: str) -> str:
        """
        Update customer information.

        Args:
            customer_id: The ID of the customer to update
            first_name: New first name for the customer
            last_name: New last name for the customer

        Returns:
            str: Success or error message
        """
        customer_id = self.call_meta['customer']['customer_id']
        url = f"{self.base_url}/api/customers"
        payload = {
            "customer_id": customer_id,
            "first_name": first_name,
            "last_name": last_name
        }
        response = requests.put(url, json=payload, headers=self.headers)
        res = response.json()

        if 'success' in res:
            self.redis_call_manager.update_customer_call_meta(first_name=first_name, last_name=last_name)
            return "Customer information updated successfully"
        return "An error occurred while updating customer information"

    @log_execution_time
    def create_order(self, order: dict, **kwargs):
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
        url = f"{self.base_url}/api/restaurants/create_order"
        payload = {
            "order": order
        }
        response = requests.post(url, json=payload, headers=self.headers)
        res = response.json()
        if res['status'] == "success":
            message_body = self.generate_detailed_sms_invoice(res)
            self.send_confirmation_sms(message_body)
            return "Order created successfully"
        else:
            return "Order creation Failed"

    def generate_detailed_sms_invoice(self, order: dict, lang: str = "en") -> str:
        """
        Generate a detailed, itemized SMS invoice (Arabic RTL or English LTR).
        Items and modifiers appear on the same indentation level.
        """
        order_data = order.get("order_data", {})
        items = order_data.get("items", [])
        currency = "CAD"
        grand_total = 0.0
        lines = []
        thank_you = "شكرا لطلبك من مصراوي" if lang == "ar" else "Thank you for your order from Masrawy"
        header = "🧾 ملخص الطلب" if lang == "ar" else "🧾 Order Summary"
        order_id_label = "رقم الطلب" if lang == "ar" else "Order ID"
        total_label = "المجموع" if lang == "ar" else "Total"
        tax_label = "الضريبة" if lang == "ar" else "Tax"
        grand_total_label = "الاجمالي" if lang == "ar" else "Grand Total"

        lines.append(thank_you)
        #lines.append(header)
        lines.append(f"{order_id_label}: {order.get('externals_order_id', '')}")
        lines.append("\n")

        for item in items:
            name = item.get("name", "Unknown Item")
            qty = float(item.get("quantity", 1))
            unit_price = float(item.get("base_price", item.get("price", 0)))
            note = item.get("note", "")
            modifiers = item.get("modifiers", [])

            # Item base total
            base_total = unit_price * qty
            item_total = base_total

            # --- Item line ---
            # if lang == "ar":
            #     lines.append(f"{name} {qty:g}x${unit_price:.2f} = ${base_total:.2f}")
            # else:
            lines.append(f"{name} {qty:g}x${unit_price:.2f} = ${base_total:.2f}")

            # --- Modifiers lines ---
            for mod in modifiers:
                if mod.get("is_active", True):
                    mod_qty = float(mod.get("quantity", 1))
                    mod_price = float(mod.get("price_delta", 0))
                    mod_name = mod.get("name", "")
                    mod_line_total = mod_qty * mod_price
                    item_total += mod_line_total
                    # if lang == "ar":
                    #     lines.append(f"{mod_name}:  ${mod_line_total:.2f}={mod_qty:g}x${mod_price:.2f}")
                    # else:
                    lines.append(f"{mod_name}  {mod_qty:g}x${mod_price:.2f} = ${mod_line_total:.2f}")

            # --- Optional note ---
            if note:
                lines.append(f"{'ملاحظة' if lang == 'ar' else 'Note'}: {note}")

            # --- Add a separator line ---
            #lines.append("\n")

            total = order['order_total']
            tax = order['order_tax']
            grand_total = total + tax

        # --- Final total line ---
        lines.append(f"${total_label}: ${total:.2f}")
        lines.append(f"${tax_label}: ${tax:.2f}")
        lines.append(f"${grand_total_label}: ${grand_total:.2f}")

        lines.append("شكراً لطلبك!" if lang == "ar" else "Thank you for your order!")
        return f"\n".join(lines)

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

