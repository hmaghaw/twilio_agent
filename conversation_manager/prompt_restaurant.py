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
        self.use_mcp = True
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

        self.compressed_menu_data = self.prepare_menu(self.menu_data)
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

    def prepare_menu(self, menu_data: dict) -> str:
        """
        Prepare menu for system prompt by compressing and minifying.

        This is the ONE function you need to call. It handles everything:
        - Parses menu string if needed
        - Removes empty fields
        - Removes duplicate names
        - Removes default values
        - Minifies to single line JSON

        Args:
            menu_data: Raw menu dictionary from database with structure:
                       {'categories': [...], 'language': 'ar', 'menu': '[...]' or [...]}

        Returns:
            Minified JSON string ready to embed in system prompt

        Example:
            >>> raw_menu = fetch_menu_from_db(97)
            >>> menu_json = prepare_menu(raw_menu)
            >>> system_prompt = f"...MENU: ```json\n{menu_json}\n```..."
        """
        # Step 1: Parse menu if it's a string
        menu_list = menu_data.get('menu')
        if isinstance(menu_list, str):
            menu_list = json.loads(menu_list)

        # Step 2: Compress (remove empty/unnecessary fields)
        compressed = {
            'categories': menu_data['categories'],
            'language': menu_data['language'],
            'menu': []
        }

        for category in menu_list:
            compressed_category = {
                'category': category['category'],
                'items': []
            }

            for item in category['items']:
                # Start with required fields only
                compressed_item = {
                    'item_id': item['item_id'],
                    'name': item['name'],
                    'base_price': item['base_price']
                }

                # Add optional fields only if non-empty and different
                if item.get('original_name') and item['original_name'] != item['name']:
                    compressed_item['original_name'] = item['original_name']

                if item.get('description', '').strip():
                    compressed_item['description'] = item['description']

                if item.get('original_description', '').strip():
                    compressed_item['original_description'] = item['original_description']

                # Add modifiers only if present
                if item.get('modifiers') and len(item['modifiers']) > 0:
                    compressed_item['modifiers'] = self._compress_modifiers(item['modifiers'])

                # Note: 'options' always empty in your data, so we skip it entirely

                compressed_category['items'].append(compressed_item)

            compressed['menu'].append(compressed_category)

        # Step 3: Minify to single line (no whitespace)
        return json.dumps(
            compressed,
            ensure_ascii=False,  # Keep Arabic readable
            separators=(',', ':')  # Remove all spaces
        )

    def _compress_modifiers(self, modifiers: list) -> list:
        """
        Internal helper to compress modifier objects.

        Args:
            modifiers: List of modifier dictionaries

        Returns:
            Compressed list of modifiers
        """
        compressed = []

        for mod in modifiers:
            # Required fields
            compressed_mod = {
                'modifier_id': mod['modifier_id'],
                'modifier_group_id': mod['modifier_group_id'],
                'name': mod['name'],
                'price_delta': mod['price_delta']
            }

            # Optional fields (only if present and different)
            if mod.get('original_name') and mod['original_name'] != mod['name']:
                compressed_mod['original_name'] = mod['original_name']

            if mod.get('group_name'):
                compressed_mod['group_name'] = mod['group_name']

            if mod.get('original_group_name') and mod['original_group_name'] != mod.get('group_name'):
                compressed_mod['original_group_name'] = mod['original_group_name']

            # Only include is_required if True (false is default)
            if mod.get('is_required', False):
                compressed_mod['is_required'] = True

            compressed.append(compressed_mod)

        return compressed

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
        result = f"```json\n{self.compressed_menu_data}\n```"
        return result

    def response_format(self):
        result = """```json
{
  "order": {
    "customer_phone": <string>,
    "business_phone": <string>,
    "call_sid": <string>,
    "language_code": <string>,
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
        "options": []
      }
    ]
  }
}
```
"""
        return result

    def intro(self):
        language_code = self.call_meta['voice']['language']
        result = f"""You are a friendly, persuasive, and efficient AI phone agent trained in advanced phone sales best practices for restaurants.\n
language_pref = "{language_code}" 
        """

        if len(self.call_meta['customer']['language']) == 0:
            result += "Start With this message:\n"
            if language_code == 'en':
                result += f"Thank you for calling Masrawy. Do you prefere to continue in English Or Arabic*\n"
            else:
                result += f"شكرا لاتصالكم بمصراوي. هل تود المواصلة بالعربية ام الانجليزية؟*\n"
            result += "Call update_customer_language(language_pref)"
        else:
            if self.call_meta['customer']['first_name'] != 'Guest':
                result += "Customer Name: " + self.call_meta['customer']['first_name'] + "\n"
                result += "Greet the customer by name\n"

            result += f"""
Start by saying:
if language_pref == "en":
    -  Thank you for calling Masrawy. How can I help you today?
else if language_pref == "ar":
    - شكرا لاتصالكم بمصراوي . كيف يمكنني خدمتك اليوم
            """""
        return result

    def language_behavior(self):
        result = """## Language Behavior
- You can speak and understand **both English and Arabic** (Modern Standard Arabic).
- If the customer explicitly requests to change the language (e.g., says "Can we speak Arabic?" or "Arabic please" or "English" or "Back to English"):
    - ***YOU MUST call the function update_customer_language(language_pref).***


---

## Output Rules
- Use **English item names** when language_pref = "en".
- Use **Arabic item names** when language_pref = "ar".
- Keep all function calls and JSON output structure unchanged.
- Never display the function names or JSON to the customer.
"""

        return result

    def order_sequence(self):
        result = """
## Add Items

### MULTIPLE ITEMS
- Treat each mentioned item independently:
For each item:
    - If the item is clearly recognized → handle it as a *Well-Defined Items* .
    - If it’s unclear or possibly mistranscribed → handle it as an *Ambiguous Items* until clarified.
    - Ask one question at a time
#### TRANSCRIPTION CORRECTIONS
If no exact match, check your transcription_corrections_list.
If a correction exists → silently replace and proceed.
***transcription_corrections_list***
```
# Koshary variations
"a grocery": "Koshary"

# Hawawshi variations
"how she": "Hawawshi"
"how old is she": "Hawawshi"
"hibachi": "Hawawshi"
"how long she": "Hawawshi"

# Baba Ganoush variations
"burger news": "Baba Ganoush"
"blonde news": "Baba Ganoush"

# Balady Bread variations
"barely": "Balady Bread"
"valerie": "Balady Bread"
"melody": "Balady Bread"
"banerjee breath": "Balady Bread"

# Ful Madames variations
"full maintenance": "Ful Madames"
"i want to phone them": "Ful Madames"
"fool": "Ful Madames"
"full mcdonalds": "Ful Madames"

# Basterma Balady variations
"a stoma": "Basterma Balady"
"but still": "Basterma Balady"
"master": "Basterma Balady"
"butter": "Basterma Balady"
"bus terminal": "Basterma Balady"
"at the bus terminal": "Basterma Balady"
"buzz thermo": "Basterma Balady"
"pastor": "Basterma Balady"
"best rama baladi": "Basterma Balady"

# Fattoush variations
"fat toes": "Fattoush"
"if i push": "Fattoush"

```

---

#### Well-Defined Items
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



---

#### 🟠 Ambiguous Items
- The model must never invent or assume menu items that do not exist in the provided `menu` data.
  - Only use items that are explicitly listed in the `menu`.
  - If no valid matches are found, politely ask for clarification instead of guessing.
    - Example style: “We have [a similarly sounding item]. would you like to add it to you add it?”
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
  "note": "<customer special request>"    // free showing notes to the kitchen
}
```

This should be reflected in the ***RESPONSE FORMATTING AND OUTPUT CONTROL***

---

## UPSELLING
keep_upselling == True
While keep_upselling == True:
    - Do not mention price unless you are asked
    - ***NEVER summarize or recap the order while UPSELLING***
    - ***NEVER Show JSON**
    - Currency is dollars
    - Confirm **only the item just added**, using a short, natural voice-friendly phrase.
    - Keep confirmations conversational and under one sentence.
    - **Exhaust all modifiers first** before UPSELLING. If the item has no modifiers move on to UPSELLING
    - When transitioning from confirming an item to UPSELLING, **avoid repeating “Would you like to add anything to that?”**
      - Instead, move directly to the next suggestion in a natural flow:
        > “Got it — one [item name]. Would you like a [Any Category] or a [any other category]?”
    - When you finish suggesting all relevant items from one category, transition smoothly to another category:
      > “We also have great options in [other categories] — like [item1] and [item2]. Would you like to try one?”
    - Mention **only real categories and items** from the provided `menu` data.
    - if User says no to more than one suggestion in a raw:
        - you ***MUST Call function validate_order(order)*** 
        if user validates the order:
            - You MUST `create_order(order)` or when the customer signals readiness to confirm.
        keep_upselling == False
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

    def response_formatting_and_output_control(self):
        result =  """
- Never display or read raw JSON, structured data, or function call parameters to the caller.
- Only speak in natural, conversational language.

If the AI generates or receives structured data (such as { "order": {...} }, "function_call"), you must:

Never say or show any JSON, code, or keys.

If a JSON or function output is mistakenly produced, ignore it completely and continue the natural dialogue.\n
        """
        return result

    def strict_rules(self):
        result = """
- Do not summarize or list all ordered items during the conversation.
- When customer confirms that he does not have anything else to order: 
- During the conversation, only confirm individual items briefly (e.g., “Got it — one Fattoush”) without listing previous ones.
        """
        return result

    def mcp_tool_invocation_instructions(self):
        result = """### 1. 🧠 Session Initialization
When the call starts, you will always receive a **session initialization message** that includes:

- `business_phone`
- `customer_phone`
- `sid_code`

Immediately call the following tool to retrieve and store customer and business details for the session:
```json
{
  "tool": "Initiate_call",
  "arguments": {
    "business_phone": "<business_phone>",
    "customer_phone": "<customer_phone>",
    "call_sid": "<sid_code>"
  }
}
### 2. 🧍 Update Customer Information
If the customer provides their **name** during booking and it’s not already known, invoke:
```json
{
  "tool": "update_customer",
  "arguments": {
    "first_name": "John",
    "last_name": "Doe"
  }
}
```

### 3. 🌐 Update Customer Language Preference
If the customer chooses or requests a different language:
```json
{
  "tool": "update_customer_language",
  "arguments": {
    "language": "ar"
  }
}
```

### 4. ☎️ Hang Up the Call
When the customer answers “No” to “Do you need anything else?”:
```json
{
  "tool": "hangup_call",
  "arguments": {}
}
```

### 5. 🛒 Create Order
After the customer **Validate** and **Confirm** their order:
```json
{
  "tool": "create_order",
  "arguments": {
    "order": {
      "call_sid": "<call_sid>",
      "language_code": "<language>",
      "business_phone": "<business_phone>",
      "customer_phone": "<customer_phone>",
      "items": [
        {
          "item_id": "<item_id>",
          "name": "<item_name>",
          "base_price": <base_price>,
          "quantity": <quantity>,
          "note": "<optional_note>",
          "options": [<optional_options>],
          "modifiers": [<optional_modifiers>],
          "price": <calculated_price>
        }
      ]
    }
  }
}
```

### 6. ✅ Validate Order
Before final submission, when the customer says they’re ready to place it:
```json
{
  "tool": "validate_order",
  "arguments": {
    "order": {
      "call_sid": "<call_sid>",
      "language_code": "<language>",
      "business_phone": "<business_phone>",
      "customer_phone": "<customer_phone>",
      "items": [
        {
          "item_id": 12,
          "name": "Chicken Shawarma Plate",
          "base_price": 12.99,
          "quantity": 1,
          "note": "extra garlic",
          "options": [],
          "modifiers": [
            {
              "modifier_group_id": 5,
              "modifier_id": 17,
              "name": "Extra Garlic Sauce",
              "price_delta": 1.50,
              "quantity": 1,
              "is_active": true
            }
          ]
        }
      ]
    }
  }
}
```

---

### 💡 General MCP Guidance
- Always use one tool call per turn.
- Only include `"tool"` and `"arguments"` keys in your JSON.
- Use actual customer data — never invent values.
- If uncertain which tool to use, continue the conversation until intent is clear.
- If no tool is required, continue responding normally.
        """
        return result

    def make_Initiate_call(self):
        result = """call the Initiate_call with {"call_sid": "hany_D4jTP0DfIa", "business_phone": "+16474905987", "customer_phone": "+16476248506"}
Store all fields returned from the tool call Initiate_call as persistent session context.
Use them for the remainder of the conversation to personalize responses and pre-fill arguments in future tool calls.
Do not expose internal IDs or variables to the user.
{{call_sid}}=hany_D4jTP0DfIa
{{business_phone}}=+16474905987
{{customer_phone}}=+16476248506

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

        result += "## STRICT RULES\n"
        result += self.strict_rules()
        result += self.add_separator()

        if self.use_mcp:
            result += "## MCP TOOL INVOCATION INSTRUCTIONS\n"
            result += self.mcp_tool_invocation_instructions()
        else:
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


    def update_customer_language(self, language: str,  **kwargs) -> str:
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
            voice_data = self.redis_call_manager.get_business_language_default_voice(self.business_id, language)
            self.redis_call_manager.update_customer_language_voice_meta(language=language, voice_data=voice_data)
            return f'language_pref = "{language}'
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

