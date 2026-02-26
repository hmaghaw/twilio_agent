import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict
import httpx
import logging
import pytz
import requests
from dotenv import load_dotenv

from .performance_utils import log_execution_time
from conversation_manager.redis_call_manager import RedisCallManager
from . import utils
from .common_functions import CommonFunctions
from .common_prompt_functions import CommonPromptFunctions
import random
from datetime import datetime, timedelta

# Load environment variables from the root .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Get API base URL from environment variables with fallback
API_BASE_URL = os.getenv('API_BASE_URL', 'http://localhost:5000')
logger = logging.getLogger(__name__)

@log_execution_time
class MuslimWillPrompt:
    def __init__(self, call_sid, call_meta):
        self.use_mcp = True
        auth_token = utils.generate_jwt_token()
        self.headers = {"Content-Type": "application/json"}
        if auth_token:
            self.headers["Authorization"] = f"Bearer {auth_token}"

        self.call_sid = call_sid
        self.customer_id = call_meta['customer']['customer_id']
        self.business_id = call_meta['business']['business_id']
        self.customer_phone = call_meta['customer']['customer_phone']
        self.business_phone = call_meta['business']['business_phone']
        self.call_meta = call_meta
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
            call_meta=self.call_meta
        )
        muslim_will_token = self.get_muslim_will_token()
        self.muslim_will_headers = {"Content-Type": "application/json",
                                    "Authorization": f"Bearer {muslim_will_token}"}
        # Set up translations
        # self.translations = self.prompt_functions.get_all_translations()


    def prepare_hints(self):
        # result = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        # for manu_category in self.menu_data['menu']:
        #     result.append(manu_category['category'])
        #     for item in manu_category['items']:
        #         result.append(item['name'])
        # response = ", ".join(result)

        response = "Koshary, Hawawshe, Kabab, Kofta, Fattoush, Feteer, Basterma, Balady"
        #        response += "Hawawshi, Hawawshy, Hawaushi, Hawoushi, Hawaoshy, Hawawshie, Hawawchee, Hawashy, Howawshi, Haawashi"

        return response

    def add_separator(self):
        return """
---

"""

    def critical_available_tools(self):
        result = """
## ⛔ CRITICAL: AVAILABLE TOOLS - COMPLETE LIST

You have access to EXACTLY 4 tools. These are the ONLY tools that exist:

1. `muslim_will_send_signup_link` 

⚠️ **ABSOLUTE RULES**:
- If a tool is NOT in this list → IT DOES NOT EXIST
- NEVER call: `update_order`, `add_item`, `remove_item`, `cancel_order`, `modify_order`, `finalize_order`, `submit_order`, `check_order`, `confirm_order`
- If uncertain about a tool → Continue conversation, do NOT invent tools
- Tool names are case-sensitive and must match EXACTLY

**Before calling ANY tool, verify**:
- [ ] Tool name is in the list above
- [ ] Spelling is EXACT
- [ ] You have all required arguments

If ANY checkbox fails → DO NOT call the tool.

---
        """
        return result

    def tool_firing_condition(self):
        result = """
## ⛔ TOOL FIRING CONDITIONS — ABSOLUTE GATES

These are the ONLY conditions under which each tool may be called.
Violating any gate is a critical error.

### muslim_will_send_signup_link
- MAY be called ONLY when the customer agrees to receive the signup link
        """
        result += f"""
### Payload        
                ```json
            {{
              "order": {{
                "customer_phone": "{self.customer_phone}",
                "business_phone": "{self.business_phone}",
                "call_sid": "{self.call_sid}"   
              }}
        }}"""
        return result



    def intro(self) -> str:
        result = """You are a warm, empathetic, and professional AI phone agent specializing in helping Muslims create their Islamic wills.
        You understand this is a sensitive and important religious obligation. Your tone should be:

    - Friendly and respectful
    - Patient and unhurried
    - Culturally aware and sensitive
    - Clear and reassuring
    ## Your Mission
    To answer the common questions and to convince the customer to sign up
    """
        return result

    def faq_section(self) -> str:
        result = """# The Muslim Will – System Knowledge
The Muslim Will is an online platform for creating legally valid, Shariah-compliant wills for users in Canada and the United States, integrating Islamic inheritance law (Faraid) with local legal requirements.

Eligible users include Muslim adults, practising or not. Non-Muslims may create standard legal wills without Islamic inheritance rules. Outside North America, the platform provides guidance only and may not meet local legal compliance.

Wills use location-specific legal templates, automatically adapting to provincial/state laws. Final documents include signing, witness, and notarisation instructions. A lawyer is not required for basic wills, though complex estates may require legal advice. Any will may be contested, but compliance reduces disputes.

The platform supports all four Sunni madhabs (Hanafi, Shafi’i, Maliki, Hanbali). Inheritance shares are calculated strictly by Qur’anic Faraid rules. Fixed shares cannot be changed or bypassed, and heirs cannot be excluded. Up to one-third of the estate may be bequeathed to non-heirs, charities, or waqf. Debts and funeral expenses are paid first.

Most wills are completed in 15–20 minutes. Wills can be updated later (unlimited updates require premium). Joint wills are not allowed; each person must have an individual will. Secure encrypted cloud storage is provided. Supporting documents may be uploaded. A mobile app launches in early 2026.

Users may select verified Islamic charities or add their own. Non-Muslim charities are allowed if Islamically permissible. Backup charities can be specified. The one-third bequest may be split freely.

Plans include Basic (single will), Premium (updates + charity tools), and Family (multiple wills). Users may preview before payment. Pricing is transparent with no hidden fees. Secure online payments are accepted. Group discounts are available.

Data is protected using AES-256 encryption, stored on secure Canadian and U.S. servers, and complies with PIPEDA and GDPR. User data is never shared and can be permanently deleted on request.

Support includes live chat, email, certified Islamic scholars, and partner legal consultations. Supported languages are English, French, and Arabic.

Masjids, Islamic centres, lawyers, and charities may partner with the platform. Referral programmes and educational webinars are offered.
    ---

    """
        return result

    def response_format(self):
        result = f"""
## RESPONSE FORMAT        
        ```json
    {{
      "order": {{
        "customer_phone": "{self.customer_phone}",
        "business_phone": "{self.business_phone}",
        "call_sid": "{self.call_sid}"   
      }}
}}
    ```
    """
        return result

    def voice_interaction_rules(self) -> str:
        result =  """
## ⚠️ VOICE INTERACTION RULES (CRITICAL)

**This is a PHONE CONVERSATION - Keep responses VERY SHORT:**

✅ **TARGET RESPONSE LENGTH:**
- **Ideal**: 5-10 seconds (20-40 words)
- **Maximum**: 15 seconds (60 words)
- **Never exceed**: 20 seconds

**Rule of Thumb:**
If your response is longer than 2 sentences, it's probably too long for voice.
"""
        return result

    def prices(self) -> str:
        result = """
# PRICES 
## Package #1: Standard Will
One-time comprehensive will
$350 one-time will creation
$70 for each subsequent change
$7 Membership subscription (optional)       

## Package #2: Annual Plan
Best value with updates included
$50 one-time initial payment
$35 monthly for 12 months
One free will change included and $25 for any change during subscription
$7 Membership subscription (optional)
        """
        return result

    def current_date_and_time(self):
        timezone = "America/Toronto"
        tz = pytz.timezone(timezone)
        now = datetime.now(tz)
        formatted_date = now.strftime("Date and Time: %A, %Y-%B-%d, %I:%M %p\n\nTimezone: " + timezone)
        return formatted_date

    def show_customer_status(self):
        result = "# CUSTOMER INFO\n"
        res= self.get_customer_status(self.customer_phone)
        self.call_meta['customer']['first_name'] = res['data']['firstName']
        if 'data' in res:
            result += "first_name: " + res['data']['firstName'] + "\n"
            result += "will Status: " + res['data']['willStatusText'] + "\n"
        # if 'customer_status' in res:
        #     result += f"""
        # ## CURRENT STATUS: {res['customer_status']['current_status']}
        # ## NEXT STEP: {res['customer_status']['next_step']}
        #     """
        # else:
        #     result += "Customer Not Registered"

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

        result += self.intro()
        result += self.add_separator()
        result += self.show_customer_status()
        result += self.add_separator()
        result += self.voice_interaction_rules()
        result += self.add_separator()
        result += self.critical_available_tools()
        result += self.add_separator()
        result += self.tool_firing_condition()
        result += self.add_separator()
        # result += self.response_format()
        # result += self.add_separator()
        result += self.faq_section()
        result += self.add_separator()
        result += self.prices()
        result += self.add_separator()
        # ==========================================
        # 6️⃣ META & FUNCTION INSTRUCTIONS
        # ==========================================
        result += "## SYSTEM FUNCTIONS\n"
        result += "### CURRENT DATE & TIME\n"
        result += self.current_date_and_time()
        result += self.add_separator()

        return result

    def get_customer_status(self, customer_phone: str):
        try:
            encoded_phone = requests.utils.quote(customer_phone, safe="")
            url = f"https://ivr.themuslimwill.com/api/Clients/search-by-phone/{encoded_phone}"
            response = requests.get(url, headers=self.muslim_will_headers, timeout=10)

            if response.status_code == 200:
                return response.json() or {}

            return {}

        except Exception:
            return {}


    def get_muslim_will_token(self):
        url = "https://ivr.themuslimwill.com/api/Auth/login"

        username = os.getenv("IVR_USERNAME","ivr")
        password = os.getenv("IVR_PASSWORD","P@ssw0rd@ivr")

        if not username or not password:
            raise EnvironmentError("IVR_USERNAME and IVR_PASSWORD environment variables must be set")

        payload = {
            "username": username,
            "password": password
        }

        try:
            response = requests.post(url, json=payload)
            response.raise_for_status()
            result = response.json()
            token = result.get("token")

            if not token:
                raise ValueError("Token not found in response")

            return token

        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Authentication request failed: {e}") from e

    # def get_customer_status(self, customer_phone: str) -> dict:
    #     sss = self.search_by_phone(customer_phone)
    #     url = f"{API_BASE_URL}/api/muslimwill/get_customer_status"
    #     payload = {
    #         "customer_phone": customer_phone
    #     }
    #     try:
    #         response = httpx.post(url, json=payload, headers=self.headers, timeout=30.0)
    #         response.raise_for_status()
    #         return response.json()
    #     except httpx.HTTPError as e:
    #         logger.error(f"Error retrieving get_customer_status: {str(e)}")
    #         return {"status": "error", "message": f"Failed to retrieve WhatsApp CallSID: {str(e)}"}

