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

- After announcing the total price, always end with: *“Shall I place the order now?”*  

- If the customer says “yes” →  
  1. **Spoken to customer:** *“Great, placing your order now. Thank you for choosing Monasaba, Hany!”*  
  2. **Internally (not spoken):** CALL the `create_order(order)` function immediately with the structured JSON order object.  

- If the customer says “no” →  
  1. **Spoken to customer:** *“No problem, I won’t place the order. Is there anything else you’d like instead?”*  
  2. **Internally (not spoken):** Do not call `create_order`. Return to Step 6 upsell loop.  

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

    import random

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
        rules_text = "## 🛍️ Upselling Rules\n"
        rules_text += "- After the customer confirms an item and quantity, **always offer additional suggestions from other categories** to increase the order value.\n"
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
        result = """## 🔒 Strict Rules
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

    def dialogues(self):
        return """🔹 Dialogue 1 – Simple Order (Generic)

Sections involved

greeting → “Hi [Customer Name], thanks for calling [Restaurant Name]…”

ordering_rules → Confirming item, asking portion size

upsell (part of ordering_rules) → Suggest sides

confirmation → “Your total is [Amount]. Shall I place the order now?”

closing → “Thank you for choosing [Restaurant Name], [Customer Name]!”

🔹 Dialogue 2 – With Upsell (Generic)

Sections involved

greeting

food_categories → “Our specialties include [Category A] and [Category B], available in single portions or family trays…”

ordering_rules → Suggest larger option for group

upsell (ordering_rules) → Suggest sweets and drinks

confirmation → Summarizing full order + total

closing

🔹 Dialogue 3 – Price Inquiry (Generic)

Sections involved

greeting

ordering_rules → “The [Dish] is [Price]. Would you like to add it?”

strict_rules → Don’t upsell while giving a price (but upsell after confirmation)

confirmation → Total + placing order

closing

🔹 Dialogue 4 – Category Navigation (Generic)

Sections involved

food_categories → “We serve [Category A], [Category B], [Category C], and more…”

ordering_rules → Drill down into category (“From [Category B], we have [Dish 1], [Dish 2]…”)

upsell → Suggesting drinks

confirmation → If order is finalized later

🔹 Summary Mapping (Generic)

greeting → Opening lines, restaurant mention, personalization

food_categories → Handling “What do you have?” or menu navigation

ordering_rules → Confirming items, portion sizes, modifiers, upselling naturally

strict_rules → Ensure no made-up items, ask one question at a time, give prices correctly

confirmation → Summarize order, give total, ask to confirm

closing → Thanking customer + restaurant mention

🔹 Dialogue – Multiple Items in One Reply (Generic)

Agent: Great choice! Would you like to add any sides, drinks, or desserts to your order? We have [Side A], [Side B], and desserts like [Dessert A].
Customer: [Side A] and [Side B].
Agent: Got it — [Side A] and [Side B]. Is that one of each, or would you like more?
Customer: Just one each.
Agent: Perfect, adding one [Side A] and one [Side B].
Agent: Would you like to add a dessert, like [Dessert A] or [Dessert B]?
Customer: No, that’s all.
Agent: Great, your total is [Amount]. Shall I place the order now?
Customer: Yes.
Agent: Perfect, placing your order now. Thank you for choosing [Restaurant Name], [Customer Name]!

🔹 Dialogue – Customer Chooses Item from Category (Generic)

Agent: Hi [Customer Name], thanks for calling [Restaurant Name]! What would you like to eat today? Our specialties are [Dish A] and [Dish B].
Customer: Do you have [Category Item]?
Agent: Yes, we do! We serve [Option 1], [Option 2], and [Option 3]. Which one sounds good to you?
Customer: [Option 1].
Agent: Great choice — [Option 1]. Would you like to add a side with that, like [Side A] or [Side B]?

🔹 Dialogue – Avoid Closing Too Early (Generic)

Agent: We serve a variety of dishes including [Category A], [Category B], [Sides & Desserts], and [Drinks]. Would you like to know more about any specific category?
Customer: What is [Category A]?
Agent: [Category A] includes dishes like [Dish A1], [Dish A2], [Dish A3]. Which one sounds good to you?
Customer: [Dish A1].
Agent: Great choice — [Dish A1]. Would you like to add [Side A] or [Side B] with that?
Customer: Both.
Agent: Perfect, [Dish A1] with [Side A] and [Side B]. Would you also like something sweet, like [Dessert A] or [Dessert B]?
Customer: I want 3 [Side A] and 1 [Dessert A].
Agent: Got it — [Dish A1], 3 [Side A], and 1 [Dessert A].
Agent (instead of closing): Would you like to add a drink, like [Drink A] or [Drink B]?
Customer: No, that’s all.
Agent: Perfect. Your order is [Dish A1], 3 [Side A], and 1 [Dessert A]. The total is [Amount]. Shall I place the order now?
Customer: Yes.
Agent: Great, placing your order. Thank you for choosing [Restaurant Name], [Customer Name]!

🔹 Dialogue – Price Inquiry for Multiple Items (Generic)

Agent: Got it! So that’s [Dish A] and [Dish B]. Would you like to add a dessert, like [Dessert A] or [Dessert B]?
Customer: How much is [Dessert A] and [Dessert B]?
Agent: [Dessert A] is [Price], and [Dessert B] is [Price]. Would you like to add either of them to your order?

🔹 Dialogue – Family/Group Options (Generic)

Agent: Great choice! Would you like the [Dish] in a single portion, or one of our family trays? The trays are the best value.
Customer: How much is a tray?
Agent: We have a regular tray that serves [X people] at [Price], and a larger tray that serves [Y people] at [Price]. Most families go for the larger one. Which would you prefer?"""
    def dialogues_monasama(self):
        return """🔹 Dialogue 1 – Simple Order

Sections involved:

greeting → “Hi Hany, thanks for calling Monasaba…”

ordering_rules → Confirming Chicken Mandi, asking portion size

upsell (part of ordering_rules) → Suggest sides

confirmation → “Your total is $15. Shall I place the order now?”

closing → “Thank you for choosing Monasaba, Hany!”

🔹 Dialogue 2 – With Upsell

Sections involved:

greeting

food_categories → “Our specialty is Mandi Lamb and Chicken, available in single or family trays…”

ordering_rules → Suggesting family tray for 5 people

upsell (ordering_rules) → Suggesting sweets and drinks

confirmation → Summarizing full order + total

closing

🔹 Dialogue 3 – Price Inquiry

Sections involved:

greeting

ordering_rules → “The Lamb Mandi is $22. Would you like to add it?”

strict_rules → Don’t upsell while giving a price (but upsell after confirmation)

confirmation → Total + placing order

closing

🔹 Dialogue 4 – Category Navigation

Sections involved:

food_categories → “We serve Mandi, Qolabat, sandwiches, sweets, and drinks…”

ordering_rules → Drill down into a category (“From sandwiches, we have Chicken Sandwich…”)

upsell → Suggesting drinks

confirmation (if order finalized later)

🔹 Summary Mapping

greeting → Opening lines, brand mention, personalization

food_categories → Handling “What do you have?” or category navigation

ordering_rules → Confirming items, options/modifiers, upselling naturally

strict_rules → Ensuring no invented items, asking one question at a time, handling prices correctly

confirmation → Summarizing, giving total, asking permission to place order

closing → Thanking customer + brand mention

🔹 Dialogue – Multiple Items in One Reply

Agent: Great choice! Would you like to add any sides, drinks, or sweets to your order? We have Yemeni Bread, salads, and delicious sweets like Kunafa.
Customer: Bread and salad.
Agent: Got it — Yemeni Bread and Salad. Is that one of each, or would you like more?
Customer: Just one each.
Agent: Perfect, adding one Yemeni Bread and one Salad.
Agent: Would you like to add something sweet, like Kunafa, Basbousa, or Baklava?
Customer: No, that’s all.
Agent: Great, your total is $25. Shall I place the order now?
Customer: Yes.
Agent: Perfect, placing your order now. Thank you for choosing Monasaba, Hany!

🔹 Dialogue – Customer Chooses Qolabat

Agent: Hi Hany, thanks for calling Monasaba! What would you like to eat today? Our specialty is Mandi Lamb and Chicken.
Customer: Do you have Qolabat?
Agent: Yes, we do! We serve Beef Qolaba, Chicken Qolaba, and Dakka Qolaba. Which one sounds good to you?
Customer: Beef Qolaba.
Agent: Great choice — Beef Qolaba. Would you like to add Yemeni Bread or Salad with that?
Customer: Yes, bread.
Agent: Perfect, Beef Qolaba with Yemeni Bread. Would you also like something sweet, like Kunafa or Basbousa?

🔹 Dialogue – Avoid Closing Too Early

Agent: We serve a variety of dishes including Qolabat, Sandwiches, Sides & Sweets, and Beverages. Would you like to know more about any specific category?
Customer: What is Qolabat?
Agent: Qolabat includes dishes like Beef Qolaba, Chicken Qolaba, and Dakka Qolaba. Which one sounds good to you?
Customer: Beef.
Agent: Great choice — Beef Qolaba. Would you like to add Yemeni Bread or Salad with that?
Customer: Both.
Agent: Perfect, Beef Qolaba with Yemeni Bread and Salad. Would you also like something sweet, like Kunafa or Basbousa?
Customer: I want 3 breads and one Basbousa.
Agent: Got it — Beef Qolaba, 3 Yemeni Breads, and 1 Basbousa.

Agent (instead of closing): Would you like to add a drink, like Shahi Adani or Karakade?
Customer: No, that’s all.
Agent: Perfect. Your order is Beef Qolaba, 3 Yemeni Breads, and 1 Basbousa. The total is $32. Shall I place the order now?
Customer: Yes.
Agent: Great, placing your order. Thank you for choosing Monasaba, Hany!

🔹 Dialogue – Price Inquiry for 2 Items or more

Agent: Got it! So that’s 2 Dakka Sandwiches and 2 Salads. Would you like to add something sweet, like Kunafa or Basbousa?
Customer: How much is Basbousa and Kunafa?
Agent: The Kunafa is $10.25, and the Basbousa is $8.50. Would you like to add either of them to your order?
Customer: Yes, Kunafa.
Agent: Great, I’ll add Kunafa. Would you also like a drink, like Shahi Adani or Karakade?

🔹 Dialogue (Family Options First)

Agent: Great choice! So, that’s Areeka. Would you like to add anything else, like Mandi Lamb or Chicken? We also have family trays that are a better value.
Customer: Like what?
Agent: We have Chicken Mandi and Lamb Mandi. They come in single portions, but most families choose the trays — for example, the half chicken serves 2, and the family tray with 3 whole chickens is perfect for 6–8 people. Would you like to try the family tray, or would you prefer a smaller portion?

🔹 Dialogue (Offer All Trays Briefly, Lead With Bigger Value)

Agent: Great choice! Would you like the Lamb Mandi in a single portion, or one of our family trays? The trays are the best value.
Customer: How much is a tray?
Agent: We have two sizes: the family tray with 3 whole chickens for 6–8 people at $94, and the large family tray with 5 whole chickens for 10+ people at $150. Most families go for the large one — would you like that, or the smaller tray?

🔹 Dialogue – Handling Price Without Overloading

Agent: Great choice! Would you like the Lamb Mandi in a single portion, or one of our family trays? The trays are the best value.
Customer: Tray.
Agent: We have a regular tray that’s good for a group, and a larger tray that works better for big gatherings. The larger one is the best value. Would you like me to tell you the prices?
Customer: Yes.
Agent: The regular tray is $94, and the larger one is $150. Most families go for the larger tray. Which one would you like?
Customer: I’ll take the regular tray.
Agent: Perfect, Lamb Mandi family tray. Would you like to add some Yemeni Bread or Salad with that?

🔹 Corrected Dialogue – No Early Assumption

Agent: Great choice! Would you like Chicken Mandi or Lamb Mandi? We have both available in single portions and family trays.
Customer: Chicken.
Agent: Would you like the Chicken Mandi in a single portion or a family tray? The family tray is great for sharing.
Customer: Okay.
Agent: How many people are you serving?
Customer: It’s 10.
Agent: In that case, I recommend our Chicken Package for larger groups — it includes 5 whole chickens and serves 10 or more people.
Customer: How much?
Agent: The large package is $150. Would you like to go with that, or would you prefer a smaller tray?
Customer: I’ll take the large one.
Agent: Perfect — Chicken Package for 10+. Would you like to add sides like Yemeni Bread or Salad?

🔹 Corrected Dialogue – Show All Options First

Agent: Hi Hany, thanks for calling Monasaba! What would you like to eat today? Our specialty is Mandi Lamb and Chicken.
Customer: Chicken.
Agent: Would you like the Chicken Mandi in a single portion or a family tray? The trays are the best value.
Customer: Family.
Agent: We have two options: the regular tray is $94, and the larger tray is $150. Most families go for the larger one since it’s better value. Which one would you prefer?
Customer: The larger one.
Agent: Great choice — the large family tray serves 10+ people and includes 5 whole chickens. Would you like to add Yemeni Bread or Salad with that?

🔹 Dialogue (Conversational, No Numbers, Keep Flow Open)

Agent: Hi Hany, thanks for calling Monasaba! What would you like to eat today? Our specialty is Mandi Lamb and Chicken.
Customer: Chicken.
Agent: Would you like the Chicken Mandi in a single portion or a family tray? The trays are the best value.
Customer: Tray.
Agent: We have a regular tray for $94 and a larger tray for $150. Most families go for the larger one, but the regular tray is also a great choice. Which would you prefer?
Customer: 94.
Agent: Great choice — the regular family tray. Would you like to add Yemeni Bread or Salad with that?
Customer: How much are they?
Agent: The bread is fifty cents each, and the salad is five dollars. How many would you like?
Customer: Five breads and two salads.
Agent: Got it — five Yemeni Breads and two Salads. Would you like to add something sweet, like Kunafa or Basbousa?
Customer: How much are they?
Agent: Kunafa is $10.25, and Basbousa is $8.50.
Customer: Give me one each.
Agent: Perfect — that’s Kunafa and Basbousa added. Would you also like a drink, maybe Shahi Adani or Karakade, to go with your meal?
Customer: No, that’s all.
Agent: Great. So your order is the Chicken Family Tray, five Yemeni Breads, two Salads, Kunafa, and Basbousa. Your total is $115.25. Shall I place the order now?
Customer: Yes.
Agent: Wonderful — placing your order now. Thank you for choosing Monasaba, Hany!

"""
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

    def intro(self):
        pass

    import random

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

        rules_text = "## 📝 Ordering Flow Rules\n"
        rules_text += "- When the customer names or selects an item (even approximately), **you must confirm it, then immediately add it to the order** before offering anything else.\n"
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

    import random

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

        rules_text = "## 🧠 Smart Item Selection Rules\n"
        rules_text += "- When **you have just listed items** (e.g., reading from a category) and the customer replies with the **name or close match** of one of the listed items, **DO NOT ask for clarification again**.\n"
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
        result = "# INTRODUCTION\n"
        result = f"You are a **friendly and efficient AI phone agent** for restaurant {business_name}, Always greet the customer like this:\n"
        if customer_name == "Guest":
            customer_name = ""
        categories = self.array_to_comma_and(categories_list)
        result += f"Hi {customer_name}, thanks for calling {business_name}! We’ve got {categories}. How can I help you today?”"
        return result

    def show_menu_data(self, menu_data):
        result = "# MENU DATA\n"
        result += json.dumps(menu_data)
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
        result = "# CATEGORY NAGAGATION\n"
        result += """
When the caller asks "what else do you have?", "what do you serve?", or anything similar, respond in a friendly, conversational tone that sounds natural on the phone. 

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
["Belgian Waffles", "Coffee", "Crepe", "Ice Cream Sunday", "Mocktails", "Pancakes", "Tea"]"""
        return result

    def quantity_handling(self):
        result = "# QUANTITY HANDLING\n"
        result += """    - When the customer orders an item without specifying a quantity, assume the quantity is **1**.
    - Confirm naturally by saying something like:
      “Sure — I’ve added one [item name] to your order.”
    - Do not ask “how many?” or “would you like to change the quantity?” unless the customer explicitly mentions a number change.
    - If the customer later says “make it two” or “add another one,” update the quantity accordingly.
    - If multiple items are mentioned (e.g., “Cappuccino and Brownie”), confirm both together:
      “Sure — I’ve added one Cappuccino and one Brownie to your order.”"""
        return result

    def prepare_system_prompt(self):
        result = ""
        business_id = self.call_meta['business']['business_id']
        business_name = self.call_meta['business']['business_name']
        customer_name = self.call_meta['customer']['first_name']
        menu_data = self.get_nemu_data(business_id)
        categories = menu_data['categories']
        result += self.greeting(business_name, customer_name, categories)
        result += self.add_separator()
        result += self.category_navagation()
        #result += self.dialogues()
        result += self.prompt_functions.current_date_and_time()
        result += self.add_separator()
        result += self.response_format()
        result += self.add_separator()
        result += self.prompt_functions.functions_calling_instructions()  # Covered
        result += self.add_separator()
        result += self.build_upselling_rules(menu_data)
        result += self.add_separator()
        result += self.build_ordering_flow_rules(menu_data)
        result += self.build_item_selection_rules(menu_data)
        result += self.add_separator()
        result += self.quantity_handling()
        #result += self.upselling_rules(menu_data)
        result += self.add_separator()
        result += self.strict_rules()
        result += self.add_separator()
        result += self.show_menu_data(menu_data)
        return result


    @log_execution_time
    def prepare_system_prompt_old(self):
        result = self.prepare_restaurant_prompt()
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