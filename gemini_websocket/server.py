"""
server.py — Gemini Live API Proxy + MCP Tool Calling

All MCP logic is inlined here (no external mcp_client module).
MCP server: https://mcp.polydial.com
"""

import asyncio
import json
import logging
import os
import random
import string
from contextlib import asynccontextmanager

import httpx
import websockets
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from conversation_manager.conversation_manager import ConversationManager
from conversation_manager.prompt_restaurant import RestaurantPrompt

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)



# My PolyDial stuff
def generate_call_sid(min_length=5, max_length=15):
    length = random.randint(min_length, max_length)
    characters = string.ascii_letters + string.digits
    random_string =  ''.join(random.choices(characters, k=length))
    return f"hany_{random_string}"

# business_phone = "+17055355550"  # Masrawy
# customer_phone = "+1647872666"

business_phone = os.environ.get("BUSINESS_PHONE", "+17055355550")
customer_phone_default = os.environ.get("CUSTOMER_PHONE", "+1647872666")

# call_sid = generate_call_sid(min_length=10, max_length=10)
# conversation = ConversationManager(call_sid, business_phone, customer_phone)
# #conversation.initialize()

# ─── Config ───────────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "AIzaSyBCOt-fKNs7YcCAKYB03JbeH40bxXiK8rE")
log.warning(GEMINI_API_KEY)
GEMINI_MODEL   = "models/gemini-3.1-flash-live-preview"
GEMINI_WS_URL  = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta."
    f"GenerativeService.BidiGenerateContent?key={GEMINI_API_KEY}"
)

MCP_BASE_URL = os.environ.get("MCP_BASE_URL", "https://mcp.polydial.com/mcp")

# SYSTEM_PROMPT = """You are a helpful, friendly customer service assistant for this business.
# You understand and speak Egyptian Arabic (عامية مصرية) fluently.
# When the user speaks or writes in Egyptian Arabic, always respond in Egyptian Arabic.
# When the user speaks or writes in English, respond in English.
# Keep responses concise, warm, and helpful.
# When you need real-time data (orders, products, bookings), use the available tools.
# After calling a tool, summarise the result naturally — do not read raw JSON aloud."""

#SYSTEM_PROMPT = conversation.system_prompt

# ═════════════════════════════════════════════════════════════════════════════
# MCP CLIENT (inlined)
# ═════════════════════════════════════════════════════════════════════════════

# Tool registry: { tool_name: tool_schema }
# Populated at startup by calling tools/list on mcp.polydial.com
_tool_registry: dict[str, dict] = {}


async def mcp_init():
    """
    Fetch all available tools from mcp.polydial.com at startup
    and store their schemas for injection into Gemini's setup.
    """
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                MCP_BASE_URL,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            r.raise_for_status()
            tools = r.json().get("result", {}).get("tools", [])

        for tool in tools:
            _tool_registry[tool["name"]] = tool
            log.info(f"  ✓ MCP tool registered: '{tool['name']}'")

        log.info(f"MCP init complete — {len(_tool_registry)} tool(s) from {MCP_BASE_URL}")

    except Exception as e:
        log.warning(f"Could not reach MCP server at {MCP_BASE_URL}: {e}")
        log.warning("Continuing without MCP tools — tool calling will be disabled")


async def mcp_call_tool(name: str, args: dict) -> dict:
    """
    Call a single tool on mcp.polydial.com and return the result as a dict.
    """
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"{MCP_BASE_URL}/tools/call",
            json={
                "jsonrpc": "2.0",
                "id":      1,
                "method":  "tools/call",
                "params":  {"name": name, "arguments": args},
            },
        )
        r.raise_for_status()

    result  = r.json().get("result", {})
    content = result.get("content", [])

    # MCP returns content as [{type: "text", text: "..."}]
    if content and content[0].get("type") == "text":
        try:
            return json.loads(content[0]["text"])
        except json.JSONDecodeError:
            return {"result": content[0]["text"]}

    return result


def mcp_get_tool_schemas() -> list[dict]:
    """
    Convert MCP tool schemas to Gemini function declaration format.
    """
    schemas = []
    for tool in _tool_registry.values():
        # Map MCP inputSchema to Gemini parameters format
        input_schema = tool.get("inputSchema", {})
        schemas.append({
            "name":        tool["name"],
            "description": tool.get("description", ""),
            "parameters": {
                "type":       "OBJECT",
                "properties": _convert_properties(input_schema.get("properties", {})),
                "required":   input_schema.get("required", []),
            },
        })
    return schemas


def _convert_properties(props: dict) -> dict:
    """Convert JSON Schema properties to Gemini-compatible format."""
    out = {}
    for name, schema in props.items():
        out[name] = {
            "type":        schema.get("type", "string").upper(),
            "description": schema.get("description", ""),
        }
    return out


# ═════════════════════════════════════════════════════════════════════════════
# FASTAPI APP
# ═════════════════════════════════════════════════════════════════════════════

def build_gemini_setup(system_prompt: str) -> dict:
    tool_schemas = mcp_get_tool_schemas()

    setup: dict = {
        "setup": {
            "model": GEMINI_MODEL,
            "generationConfig": {
                # ❌ REMOVE THIS: "responseModalities": ["AUDIO", "TEXT"],
                # ✅ CHANGE TO THIS:
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": "Aoede"}
                    }
                },
            },
            "systemInstruction": {
                "parts": [{"text": system_prompt}]
            },
        }
    }

    if tool_schemas:
        setup["setup"]["tools"] = [{"function_declarations": tool_schemas}]
        log.info(f"Gemini setup: {len(tool_schemas)} tool(s) injected: "
                 f"{[t['name'] for t in tool_schemas]}")

    return setup


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("🎙️  Starting Gemini Voice Widget Server")
    await mcp_init()
    yield
    log.info("Server shutting down")


app = FastAPI(title="Gemini Voice Widget", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # restrict to your domains in production
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="public"), name="static")


@app.get("/health")
async def health():
    return {"status": "ok", "mcp_tools": list(_tool_registry.keys())}


# ═════════════════════════════════════════════════════════════════════════════
# WEBSOCKET SESSION
# ═════════════════════════════════════════════════════════════════════════════

@app.websocket("/ws")
async def websocket_proxy(client_ws: WebSocket):
    await client_ws.accept()
    client_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    # Each session gets its own conversation
    call_sid = generate_call_sid(min_length=10, max_length=10)
    conversation = ConversationManager(call_sid, business_phone, customer_phone_default)
    await conversation.initialize()
    system_prompt  = conversation.system_prompt
    log.info(f"[{client_id}] Client connected | call_sid={call_sid}")


    gemini_ws    = None
    msg_queue    = []
    gemini_ready = asyncio.Event()

    async def send_to_gemini(payload: dict):
        if gemini_ws is None or not gemini_ready.is_set():
            msg_queue.append(payload)
            return
        await gemini_ws.send(json.dumps(payload))

    # ── Gemini → Client (with MCP tool interception) ─────────────────────────
    async def relay_gemini_to_client():
        nonlocal gemini_ws
        try:
            async with websockets.connect(
                GEMINI_WS_URL,
                additional_headers={"Content-Type": "application/json"},
                ping_interval=20,
                ping_timeout=10,
            ) as ws:
                gemini_ws = ws

                await ws.send(json.dumps(build_gemini_setup(system_prompt )))
                log.info(f"[{client_id}] Gemini setup sent")

                gemini_ready.set()
                for queued in msg_queue:
                    await ws.send(json.dumps(queued))
                msg_queue.clear()

                await _safe_send(client_ws, {"type": "status", "status": "ready"})

                async for raw in ws:
                    msg = _parse_json(raw)
                    if msg is None:
                        continue

                    # Setup complete
                    if "setupComplete" in msg:
                        await _safe_send(client_ws, {"type": "setup_complete"})
                        continue

                    # ── MCP tool call interception ────────────────────────────
                    # Gemini decided to call a tool. We handle it entirely
                    # server-side: call mcp.polydial.com, return the result,
                    # and let Gemini continue — the browser never sees raw data.
                    if "toolCall" in msg:
                        await _handle_tool_calls(client_id, msg["toolCall"], ws, client_ws)
                        continue

                    # Audio + text chunks
                    parts = (
                        msg.get("serverContent", {})
                           .get("modelTurn", {})
                           .get("parts", [])
                    )
                    for part in parts:
                        if "inlineData" in part:
                            await _safe_send(client_ws, {
                                "type":     "audio",
                                "data":     part["inlineData"]["data"],
                                "mimeType": part["inlineData"].get("mimeType", "audio/pcm;rate=24000"),
                            })
                        if "text" in part:
                            await _safe_send(client_ws, {"type": "text", "text": part["text"]})

                    # Turn complete
                    if msg.get("serverContent", {}).get("turnComplete"):
                        await _safe_send(client_ws, {"type": "turn_complete"})

                    # Voice transcription
                    transcription = msg.get("serverContent", {}).get("inputTranscription")
                    if transcription and "text" in transcription:
                        await _safe_send(client_ws, {"type": "transcription", "text": transcription["text"]})

        except websockets.exceptions.ConnectionClosed as e:
            log.warning(f"[{client_id}] Gemini WS closed: {e}")
            await _safe_send(client_ws, {"type": "status", "status": "disconnected"})
        except Exception as e:
            log.error(f"[{client_id}] Gemini relay error: {e}")
            await _safe_send(client_ws, {"type": "error", "message": "AI service error. Please try again."})

    # ── Client → Gemini ───────────────────────────────────────────────────────
    async def relay_client_to_gemini():
        try:
            while True:
                data = await client_ws.receive_text()
                msg  = _parse_json(data)
                if msg is None:
                    continue

                t = msg.get("type")

                if t == "connect":
                    pass

                elif t == "audio_chunk":
                    await send_to_gemini({
                        "realtimeInput": {
                            "audio": {
                                "mimeType": "audio/pcm;rate=16000",
                                "data": msg["data"]
                            }
                        }
                    })

                elif t == "text":
                    await send_to_gemini({
                        "client_content": {
                            "turns": [{"role": "user", "parts": [{"text": msg["text"]}]}],
                            "turn_complete": True,
                        }
                    })

                elif t == "end_of_speech":
                    await send_to_gemini({"realtimeInput": {"audioStreamEnd": True}})

                else:
                    log.warning(f"[{client_id}] Unknown message type: {t}")

        except WebSocketDisconnect:
            log.info(f"[{client_id}] Client disconnected")
        except Exception as e:
            log.error(f"[{client_id}] Client relay error: {e}")

    # ── Run both concurrently ─────────────────────────────────────────────────
    try:
        gemini_task = asyncio.create_task(relay_gemini_to_client())
        client_task = asyncio.create_task(relay_client_to_gemini())
        done, pending = await asyncio.wait(
            [gemini_task, client_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    except Exception as e:
        log.error(f"[{client_id}] Session error: {e}")
    finally:
        log.info(f"[{client_id}] Session ended")


# ═════════════════════════════════════════════════════════════════════════════
# MCP TOOL CALL HANDLER
# ═════════════════════════════════════════════════════════════════════════════

async def _handle_tool_calls(
    client_id: str,
    tool_call: dict,
    gemini_ws,
    client_ws: WebSocket,
):
    """
    Intercept Gemini's toolCall, execute each function against
    mcp.polydial.com, and return all results to Gemini in one shot.

    Gemini toolCall shape:
    {
        "functionCalls": [
            { "id": "call_abc", "name": "get_menu", "args": { "category": "pizza" } }
        ]
    }
    """
    function_calls = tool_call.get("functionCalls", [])
    if not function_calls:
        return

    tool_names = [fc["name"] for fc in function_calls]
    log.info(f"[{client_id}] MCP tool call(s): {tool_names}")

    # Let the browser show a subtle "looking that up..." indicator
    await _safe_send(client_ws, {"type": "tool_status", "tools": tool_names})

    responses = []
    for fc in function_calls:
        call_id   = fc.get("id", "")
        tool_name = fc.get("name", "")
        tool_args = fc.get("args", {})

        try:
            result = await mcp_call_tool(tool_name, tool_args)
            log.info(f"[{client_id}] '{tool_name}' → {result}")
        except Exception as e:
            log.error(f"[{client_id}] '{tool_name}' failed: {e}")
            result = {"error": str(e)}

        responses.append({"id": call_id, "name": tool_name, "response": result})

    await gemini_ws.send(json.dumps({
        "tool_response": {"function_responses": responses}
    }))
    log.info(f"[{client_id}] tool_response sent to Gemini")


# ═════════════════════════════════════════════════════════════════════════════
# UTILITIES
# ═════════════════════════════════════════════════════════════════════════════

async def _safe_send(ws: WebSocket, data: dict):
    try:
        await ws.send_json(data)
    except Exception:
        pass


def _parse_json(raw) -> dict | None:
    try:
        return json.loads(raw if isinstance(raw, str) else raw.decode())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


# ─── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=4000, reload=False)