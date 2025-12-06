# MCP streamable-http Integration Guide

Quick reference for integrating with FastMCP's `streamable-http` transport.

---

## 🔑 Critical Requirements

### 1. Use JSON-RPC 2.0 over HTTP (not SSE/WebSocket)
```python
import httpx  # Standard HTTP client

# Not sse_client or streamable_http_client!
```

### 2. Required Headers
```python
headers = {
    "Accept": "application/json",        # Required - returns 406 without it
    "Content-Type": "application/json"
}
```

### 3. Session Management

**Initialize once, get session ID from response header:**
```python
init_response = await client.post(url, json={...}, headers=headers)
session_id = init_response.headers['mcp-session-id']  # From header, not body!
```

**Include session ID in all subsequent requests:**
```python
headers["mcp-session-id"] = session_id  # Must include in every request
```

---

## 📝 Complete Example
```python
import httpx
import asyncio

async def mcp_example():
    url = "https://mcp.polydial.com/mcp"
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        # Step 1: Initialize and get session ID
        init_response = await client.post(url, 
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "my-app", "version": "1.0.0"}
                }
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json"
            }
        )
        
        # Extract session ID from response header
        session_id = init_response.headers.get('mcp-session-id')
        print(f"Session ID: {session_id}")
        
        # Step 2: List tools (with session ID)
        tools_response = await client.post(url,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/list",
                "params": {}
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "mcp-session-id": session_id  # Include session ID
            }
        )
        
        result = tools_response.json()
        tools = result['result']['tools']
        print(f"Found {len(tools)} tools")
        
        # Step 3: Call a tool (with session ID)
        call_response = await client.post(url,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "Initiate_call",
                    "arguments": {
                        "business_phone": "+1234567890",
                        "customer_phone": "+0987654321",
                        "call_sid": "test-123"
                    }
                }
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "mcp-session-id": session_id  # Include session ID
            }
        )
        
        call_result = call_response.json()
        print(f"Tool result: {call_result['result']}")

asyncio.run(mcp_example())
```

---

## 🎯 Key Points

| Component | Value | Notes |
|-----------|-------|-------|
| **Protocol** | JSON-RPC 2.0 over HTTP | Not SSE or WebSocket |
| **Session ID Location** | Response header: `mcp-session-id` | Not in cookies or body |
| **Session ID Usage** | Request header: `mcp-session-id` | Required for all requests after init |
| **Accept Header** | `application/json` | Returns 406 without it |
| **Method Names** | `initialize`, `tools/list`, `tools/call` | Note the slash in `tools/*` |
| **Response Structure** | `result['result']['tools']` | Data nested in `result` key |

---

## ⚠️ Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| `406 Not Acceptable` | Missing `Accept: application/json` | Add header |
| `400 Missing session ID` | No `mcp-session-id` in request | Include session ID from init |
| `404 Not Found` | Wrong endpoint path | Use base URL + JSON-RPC methods |

---

## 📦 Dependencies
```bash
pip install httpx
```

---

## 🔗 References

- JSON-RPC 2.0 Spec: https://www.jsonrpc.org/specification
- FastMCP Docs: https://github.com/jlowin/fastmcp