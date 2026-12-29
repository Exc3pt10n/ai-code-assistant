"""Bleibt ein MCP-Server, der das Ende der Eingabe nicht beachtet, nach dem Beenden der App übrig?"""
import json, os, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "/home/claude/ai-code-assistant/pruefung")
import schein
from klient import Klient, projekt
B = Path("/tmp/w/mcpende"); subprocess.run(["rm", "-rf", str(B)]); B.mkdir()
(B / "mcpsrv.py").write_text('''import json, sys, threading, time
def lies():
    for z in sys.stdin:
        m = json.loads(z)
        if "id" in m:
            r = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "1"}}, "tools/list": {"tools": []}}.get(m["method"], {})
            print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
threading.Thread(target=lies, daemon=True).start()
time.sleep(300)
''')
URL = schein.start(9871); P = projekt(B / "p", {"a.py": "x=1\n"})
K = Klient(B, P, {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "language": "de", "num_ctx": 16384, "ctx_auto": False}, port=8871)
print(K.api("/api/mcp/save", {"name": "x", "command": sys.executable, "args": str(B / "mcpsrv.py"), "enabled": True}, fehler_ok=True)); time.sleep(3)
da = lambda: subprocess.run("pgrep -af mcpsrv.py | grep -v pgrep", shell=True, capture_output=True, text=True).stdout
print("vorher", da()); t = time.time(); K.p.send_signal(getattr(signal, sys.argv[1]))
while K.p.poll() is None and time.time() - t < 25: time.sleep(.1)
print(sys.argv[1], "Exit", K.p.poll(), round(time.time() - t, 1), "s"); time.sleep(2); print("nachher:", da()); os._exit(0)
