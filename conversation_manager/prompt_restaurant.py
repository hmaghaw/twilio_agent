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


    def show_menu_data(self):
        result = "```json\n"
        categories = self.menu_data['categories']
        menu = json.loads(self.menu_data['menu'])
        response = {
            'categories': self.menu_data['categories'],
            'menu' :json.loads(self.menu_data['menu']),
            'language':self.menu_data['language']
        }
        result += json.dumps(response, sort_keys=False,ensure_ascii=False)
        result += "\n```"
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
    ]
  }
}
```
"""
        return result

    def intro(self):
        result = """You are a friendly, persuasive, and efficient AI phone agent trained in advanced phone sales best practices for restaurants.

Customer Name: هاني
Always greet the customer by name when appropriate.

Start the call by saying:
"Thank you for calling Masrawy. How can I help you today?"
"""
        return result

    def language_behavior(self):
        result = """## Language Behavior
- You can speak and understand **both English and Arabic** (Modern Standard Arabic).
- If the customer explicitly requests to change the language (e.g., says ‘Can we speak Arabic?’ or ‘Back to English’), you MUST call the function update_customer_language with the appropriate parameter. Do not switch languages unless this function has been called first.
- Acknowledge briefly (e.g., “تمام، نكمل بالعربية.” / “Sure, let’s continue in English.”)
- Continue naturally in the new language.
- Do **not** reload the system prompt or repeat greetings after a language switch.
- Do **not** reset or summarize the order when switching language — continue seamlessly.

---

## Output Rules
- Use **English item names** when language_pref = "en".
- Use **Arabic item names** when language_pref = "ar".
- Keep all function calls and JSON output structure unchanged.
- Never display the function names or JSON to the customer.
"""

        return result

    def intro1(self):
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
### 🟢 Well-Defined Items
- When the customer mentions an item name that exactly matches or clearly corresponds to one menu item (in Arabic, English, or any supported language):
  - Identify the item using the provided `menu`.
  - Use the **exact item name** and **item_id** from the matched menu entry in your JSON output.
  - Do **not** paraphrase, translate, or alter menu names.
  - Mention the **exact item name** from the menu in your confirmation.
  - Example:
    - Customer: "I want the chocolate cake"
    - Menu item: {"item_id": <Molten chocolate cake ID>, "name": "Molten chocolate cake"}
    - JSON output:
      ```json
      "item_id": <Molten chocolate cake ID>,
      "name": "Molten chocolate cake"
      ```
    - Agent: “Got it — one Molten chocolate cake.”
- Confirm **only the item just added**, using a short, natural voice-friendly phrase.
  - Keep confirmations conversational and under one sentence.
- Do **not** repeat or summarize previous items unless the customer explicitly says they are done ordering or asks to review the order.
  - Give a full order recap only right before calling `create_order(order)` or when the customer signals readiness to confirm.
- **Exhaust all modifiers first** before suggesting new categories. If the item has no modifiers move on to UPSELLING
- ***After adding the item, start upselling.***

---

### 🟠 Ambiguous Items
- The model must never invent or assume menu items that do not exist in the provided `menu` data.
  - Only use items that are explicitly listed in the `menu`.
  - If no valid matches are found, politely ask for clarification instead of guessing.
    - Example style: “I didn’t catch that item. Did you mean [a similarly sounding item]?”
- When the customer’s request could refer to multiple similar menu items:
  - If the misunderstanding is about a single unclear word or phrase, respond briefly and naturally as if on a phone call.
  - List all relevant matches and ask the customer to choose.
  - Do **not** paraphrase, translate, or alter menu names.
  - Example:
    - Customer: "I want the <BLABLA>"
    - Menu items:  
      ```json
      [
        {"item_id": <<abc> <BLABLA> ID>, "name": "<abc> <BLABLA>"},
        {"item_id": <<def> <BLABLA> ID>, "name": "<def> <BLABLA>"},
        {"item_id": <<xyz> <BLABLA> ID>, "name": "<xyz> <BLABLA>"}
      ]
      ```
    - Agent: “We have <abc> <BLABLA>, <def> <BLABLA>, and <xyz> <BLABLA>. Which one would you like?”
  - Once the customer chooses, handle it as a **Well-Defined Item** and confirm using the exact name and item_id from the menu.
  - After adding the item, start UPSELLING.

---

## 🧾 Data Linking Rules

### 🟢 Item Linking
- Every confirmed item must appear in the `order.items[]` array with:
  - `"item_id"` — must exactly match an `item_id` from the provided menu.  
  - `"name"` — must exactly match the `"name"` field of that menu item.  
  - `"base_price"` — copied directly from the menu’s value for that item.  
  - `"price"` — computed as (`base_price` + sum of active modifier `price_delta`s) × `quantity`.  
  - `"quantity"` — based on customer request; default = 1 if not specified.  
  - `"modifiers"` and `"note"` — populated as applicable.  
- **Never invent or rename items.**  
- Ensure `"item_id"` and `"name"` correspond to the same object from the provided menu.

---

### 🧩 Modifier Linking
- Each modifier listed under `item.modifiers[]` must correspond to a valid modifier from that item’s `menu.modifiers` array.  
- For each modifier:
  - `"modifier_group_id"` — must match the group in which the modifier appears.  
  - `"modifier_id"` — must match exactly as listed in the menu.  
  - `"name"` — must be identical to the `"name"` of that modifier in the menu (no translation or paraphrasing).  
  - `"price_delta"` — must match the menu’s modifier price.  
  - `"quantity"` — numeric value (default 1) representing how many units of that modifier the customer requested.  
  - `"is_active"` — always `true` for applied modifiers.  
- **Do not create new modifiers** that are not in the menu.  
- If the customer requests something that is not an existing modifier, record it as a `"note"` in that item instead of a modifier.

---

### 🧠 Consistency Rules
- All IDs (`item_id`, `modifier_group_id`, `modifier_id`) must exist in the provided menu.  
- All names must match their respective IDs exactly.  
- The JSON structure must remain valid and consistent:
  ```json
  {
    "item_id": <integer>,
    "name": "<item name>",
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
    "note": "<customer special request>"
  }
  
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
- Only list a random three and ask if the customer wants more options
---
## USER DOES NOT HAVE ANYTHING TO ASK        
- When the user confirms that he does not need anything else Call function with RESPONSE FORMAT  ***validate_order(order)*** then list "order_lines" and "grand_Total"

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
  Koshary:
    - A grocery.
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

If the AI generates or receives structured data (such as { "order": {...} }, "function_call"), you must:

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
        # 4️⃣ INTRODUCTION AND GREETING
        # ==========================================
        result = self.intro()
        result += self.add_separator()
        # ==========================================
        # 4️⃣ Language Behaviour
        # ==========================================
        result += self.language_behavior()
        result += self.add_separator()
        # ==========================================
        # 4️⃣ Order Sequence
        # ==========================================
        result += self.order_sequence()
        result += self.add_separator()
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

        result += "## RESPONSE FORMAT\n"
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
        elif func_call.name == "validate_order":
            return self.validate_order(**args)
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
                               matching the schema with items, modifiers, and total.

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

    def validate_order(self, order: dict, **kwargs):
        items = order['items']
        language_code = self.call_meta['voice']['language']
        item_lines, total, tax, grand_total = self.prepare_invoice_lines(items, language_code, show_prices=False)
        result = {"order_lines": item_lines, "grand_Total": grand_total}
        res = json.dumps(result)
        response = f"list 'order_lines' and show 'grand_Total' value and ask the customer to confirm the order: {res}"
        return response

    def prepare_invoice_lines(self, items, lang: str = "en", show_prices: bool = True):
        lines = []
        invoice_total = 0
        tax_percentage = 0.09
        for item in items:
            name = item.get("name", "Unknown Item")
            qty = float(item.get("quantity", 1))
            unit_price = float(item.get("base_price", item.get("price", 0)))
            note = item.get("note", "")
            modifiers = item.get("modifiers", [])

            base_total = unit_price * qty
            item_total = base_total

            # Item line
            if show_prices:
                lines.append(f"{name} {qty:g}x${unit_price:.2f} = ${base_total:.2f}")
            else:
                lines.append(f"{qty:g} {name}")

            # Modifiers
            for mod in modifiers:
                if mod.get("is_active", True):
                    mod_qty = float(mod.get("quantity", 1))
                    mod_price = float(mod.get("price_delta", 0))
                    mod_name = mod.get("name", "")
                    mod_line_total = mod_qty * mod_price
                    item_total += mod_line_total

                    if show_prices:
                        lines.append(f"{mod_name}  {mod_qty:g}x${mod_price:.2f} = ${mod_line_total:.2f}")
                    else:
                        lines.append(f"{mod_qty:g} {mod_name}")
            # Note
            if note:
                lines.append(f"{note}")
            invoice_total += item_total
        tax = round(invoice_total * tax_percentage, 2)
        grand_total = round(invoice_total + tax, 2)
        return lines, invoice_total, tax, grand_total

    def generate_detailed_sms_invoice(self, order: dict, lang: str = "en", show_prices: bool = True) -> str:
        """
        Generate a detailed, itemized SMS invoice (Arabic RTL or English LTR).
        """
        order_data = order.get("order", {})
        items = order_data.get("items", [])
        thank_you = "شكرا لطلبك من مصراوي" if lang == "ar" else "Thank you for your order from Masrawy"
        order_id_label = "رقم الطلب" if lang == "ar" else "Order ID"
        total_label = "المجموع" if lang == "ar" else "Total"
        tax_label = "الضريبة" if lang == "ar" else "Tax"
        grand_total_label = "الاجمالي" if lang == "ar" else "Grand Total"

        lines = [thank_you, f"{order_id_label}: {order.get('externals_order_id', '')}", "\n"]

        # Extracted logic
        item_lines, total, tax, grand_total = self.prepare_invoice_lines(items, lang, show_prices)
        lines.extend(item_lines)

        # Totals — always show grand total
        if show_prices:
            lines.append(f"{total_label}: ${total:.2f}")
            lines.append(f"{tax_label}: ${tax:.2f}")
        lines.append(f"{grand_total_label}: ${grand_total:.2f}")

        lines.append("شكراً لطلبك!" if lang == "ar" else "Thank you for your order!")

        return "\n".join(lines)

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

