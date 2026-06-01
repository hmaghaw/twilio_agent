# WhatsApp Business API Documentation

## Overview

This project integrates with the **WhatsApp Business API** via the **Meta Graph API** to send and receive messages programmatically. The integration uses a webhook to receive inbound messages and the Graph API to send outbound messages.

---

## Architecture

```
User (WhatsApp) ──► Meta Servers ──► Webhook (POST /webhook) ──► Your App
Your App        ──► Graph API    ──► Meta Servers             ──► User (WhatsApp)
```

### Key Components

| Component | Description |
|---|---|
| **Webhook** | Receives inbound messages and events from WhatsApp |
| **Graph API** | Sends outbound messages to users |
| **Verify Token** | Secret used during webhook registration to prove ownership |
| **Access Token** | Bearer token to authenticate Graph API calls |
| **Phone Number ID** | The WhatsApp Business phone number ID (not the number itself) |

---

## Environment Variables

```env
WHATSAPP_ACCESS_TOKEN=your_meta_access_token
WHATSAPP_VERIFY_TOKEN=your_custom_verify_token
WHATSAPP_PHONE_NUMBER_ID=1032272329966741
```

---

## Webhook

### Verification (GET)

When you register your webhook with Meta, it sends a GET request to confirm ownership.

```
GET /webhook?hub.mode=subscribe&hub.challenge=CHALLENGE&hub.verify_token=YOUR_TOKEN
```

Your endpoint must return the `hub.challenge` value with a `200` status if the token matches.

### Inbound Message (POST)

Every inbound WhatsApp message arrives as a POST to your webhook.

**Sample Payload:**
```json
{
  "entry": [{
    "changes": [{
      "value": {
        "metadata": {
          "display_phone_number": "1234567890"
        },
        "contacts": [{
          "wa_id": "201117666817"
        }],
        "messages": [{
          "text": {
            "body": "Hello!"
          }
        }]
      }
    }]
  }]
}
```

**Extracting key fields:**
```python
business_phone = payload['entry'][0]['changes'][0]['value']['metadata']['display_phone_number']
customer_phone = payload['entry'][0]['changes'][0]['value']['contacts'][0]['wa_id']
user_input     = payload['entry'][0]['changes'][0]['value']['messages'][0]['text']['body']
```

> ⚠️ **Always return `200 OK` immediately** after receiving a webhook event, even before processing. Meta will retry delivery if it doesn't get a fast acknowledgment.

---

## Sending Messages

**Base URL:**
```
https://graph.facebook.com/v22.0/{PHONE_NUMBER_ID}/messages
```

**Headers (required for all requests):**
```python
headers = {
    "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}",
    "Content-Type": "application/json"
}
```

---

### 1. Text Message

Send a plain text message to a user.

**Payload:**
```json
{
  "messaging_product": "whatsapp",
  "to": "201117666817",
  "type": "text",
  "text": {
    "body": "Welcome! Would you like pickup or delivery?"
  }
}
```

**Python Method:**
```python
async def send_whatsapp_message(phone_number_id: str, to: str, message: str) -> dict:
    url = f"https://graph.facebook.com/v22.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}",
        "Content-Type": "application/json"
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": message}
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

# Usage
await send_whatsapp_message(
    phone_number_id="1032272329966741",
    to="201117666817",
    message="Welcome! Would you like pickup or delivery?"
)
```

---

### 2. Voice / Audio Message

Send an audio file (e.g. a voice note) to a user. The file must be hosted at a publicly accessible URL or uploaded to Meta's media endpoint first.

**Payload (using URL):**
```json
{
  "messaging_product": "whatsapp",
  "to": "201117666817",
  "type": "audio",
  "audio": {
    "link": "https://example.com/audio/voice_note.ogg"
  }
}
```

**Payload (using uploaded media ID):**
```json
{
  "messaging_product": "whatsapp",
  "to": "201117666817",
  "type": "audio",
  "audio": {
    "id": "MEDIA_ID_FROM_UPLOAD"
  }
}
```

**Python Method:**
```python
async def send_whatsapp_audio(
    phone_number_id: str,
    to: str,
    audio_url: str = None,
    media_id: str = None
) -> dict:
    url = f"https://graph.facebook.com/v22.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}",
        "Content-Type": "application/json"
    }

    if not audio_url and not media_id:
        raise ValueError("Provide either audio_url or media_id")

    audio_source = {"link": audio_url} if audio_url else {"id": media_id}

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "audio",
        "audio": audio_source
    }
    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

# Usage
await send_whatsapp_audio(
    phone_number_id="1032272329966741",
    to="201117666817",
    audio_url="https://example.com/audio/voice_note.ogg"
)
```

**Supported audio formats:** `AAC`, `MP4`, `MPEG`, `AMR`, `OGG` (OPUS codec required for OGG)

> To upload media first and get a `media_id`, see the [Upload Media](#uploading-media) section below.

---

### 3. Template Message

Template messages are pre-approved message formats required for initiating conversations (outside the 24-hour messaging window).

**Payload (no variables):**
```json
{
  "messaging_product": "whatsapp",
  "to": "201117666817",
  "type": "template",
  "template": {
    "name": "hello_world",
    "language": {
      "code": "en_US"
    }
  }
}
```

**Payload (with body variables):**
```json
{
  "messaging_product": "whatsapp",
  "to": "201117666817",
  "type": "template",
  "template": {
    "name": "order_confirmation",
    "language": {
      "code": "en_US"
    },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "John" },
          { "type": "text", "text": "#ORD-9921" }
        ]
      }
    ]
  }
}
```

**Python Method:**
```python
async def send_whatsapp_template(
    phone_number_id: str,
    to: str,
    template_name: str,
    language_code: str = "en_US",
    body_parameters: list[str] = None
) -> dict:
    url = f"https://graph.facebook.com/v22.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}",
        "Content-Type": "application/json"
    }

    template = {
        "name": template_name,
        "language": {"code": language_code}
    }

    if body_parameters:
        template["components"] = [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": param}
                    for param in body_parameters
                ]
            }
        ]

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": template
    }

    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

# Usage — no variables
await send_whatsapp_template(
    phone_number_id="1032272329966741",
    to="201117666817",
    template_name="hello_world"
)

# Usage — with variables (maps to {{1}}, {{2}} in template)
await send_whatsapp_template(
    phone_number_id="1032272329966741",
    to="201117666817",
    template_name="order_confirmation",
    language_code="en_US",
    body_parameters=["John", "#ORD-9921"]
)
```

---

## Uploading Media

To send audio or other media by ID, upload it to Meta first.

```python
async def upload_whatsapp_media(
    phone_number_id: str,
    file_path: str,
    mime_type: str = "audio/ogg"
) -> str:
    """Returns the media_id to use in subsequent message sends."""
    url = f"https://graph.facebook.com/v22.0/{phone_number_id}/media"
    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}"
    }
    with open(file_path, "rb") as f:
        files = {
            "file": (file_path, f, mime_type),
            "messaging_product": (None, "whatsapp")
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(url, headers=headers, files=files)
            response.raise_for_status()
            return response.json()["id"]  # media_id

# Usage
media_id = await upload_whatsapp_media(
    phone_number_id="1032272329966741",
    file_path="voice_note.ogg",
    mime_type="audio/ogg"
)
await send_whatsapp_audio(phone_number_id="1032272329966741", to="201117666817", media_id=media_id)
```

---

## Internal API

### Get or Create Call SID

Maps a `(business_phone, customer_phone)` pair to a session ID.

```
POST http://127.0.0.1:5000/api/whatsapp/get_call_sid
```

**Request:**
```json
{
  "business_phone": "1234567890",
  "customer_phone": "+201117666817"
}
```

**Response:**
```json
{
  "action": "created_new",
  "call_sid": 16,
  "status": "success"
}
```

| `action` value | Meaning |
|---|---|
| `created_new` | First time this phone pair is seen — new session created |
| `found_existing` | Session already exists — existing ID returned |

```python
async def get_call_sid(business_phone: str, customer_phone: str) -> int:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "http://127.0.0.1:5000/api/whatsapp/get_call_sid",
            json={"business_phone": business_phone, "customer_phone": customer_phone}
        )
        response.raise_for_status()
        return response.json()["call_sid"]
```

---

## Error Handling

```python
async def safe_send(phone_number_id: str, to: str, message: str):
    try:
        result = await send_whatsapp_message(phone_number_id, to, message)
        logger.info(f"Message sent: {result}")
        return result
    except httpx.HTTPStatusError as e:
        logger.error(f"Graph API error {e.response.status_code}: {e.response.text}")
        raise
    except httpx.RequestError as e:
        logger.error(f"Network error: {e}")
        raise
```

**Common error codes:**

| Code | Meaning |
|---|---|
| `400` | Bad request — malformed payload or invalid phone number |
| `401` | Unauthorized — invalid or expired access token |
| `403` | Forbidden — missing permissions on the app |
| `429` | Rate limited — too many requests |
| `500` | Meta server error — retry with backoff |

---

## Quick Reference

| Action | Method | Endpoint |
|---|---|---|
| Verify webhook | GET | `/webhook` |
| Receive message | POST | `/webhook` |
| Send text | POST | `graph.facebook.com/v22.0/{id}/messages` |
| Send audio | POST | `graph.facebook.com/v22.0/{id}/messages` |
| Send template | POST | `graph.facebook.com/v22.0/{id}/messages` |
| Upload media | POST | `graph.facebook.com/v22.0/{id}/media` |
| Get call SID | POST | `localhost:5000/api/whatsapp/get_call_sid` |
