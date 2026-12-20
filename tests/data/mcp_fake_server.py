"""Kleiner MCP-Server für Tests (stdio, eine JSON-Nachricht je Zeile)."""
import json
import sys

TOOLS = [
    {"name": "echo", "description": "Gibt den Text zurück.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "fail", "description": "Liefert immer einen Fehler.", "inputSchema": {"type": "object"}},
]
print("das ist kein JSON und muss überlesen werden", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    m, rid = msg.get("method"), msg.get("id")
    if rid is None:
        continue
    if m == "initialize":
        res = {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}},
               "serverInfo": {"name": "fake", "version": "1"}}
    elif m == "tools/list":
        res = {"tools": TOOLS}
    elif m == "tools/call":
        a = msg["params"].get("arguments") or {}
        if msg["params"]["name"] == "echo":
            res = {"content": [{"type": "text", "text": "ECHO " + str(a.get("text"))}]}
        else:
            res = {"content": [{"type": "text", "text": "kaputt"}], "isError": True}
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unbekannt"}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": res}), flush=True)
