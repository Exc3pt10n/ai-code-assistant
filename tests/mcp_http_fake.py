"""Nachgestellter MCP-Server über „Streamable HTTP“ für Tests. Merkt sich jede Anfrage in `.anfragen`."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOOLS = [{"name": "echo", "description": "Gibt Text zurück", "inputSchema": {"type": "object"}}]


class Server:
    def __init__(self, key="", strom=False, weiter_zu=None, status=None):
        self.key, self.strom, self.weiter_zu, self.status = key, strom, weiter_zu, status
        self.anfragen: list[dict] = []
        self.sitzungen: set[str] = set()
        self.pause = 0.0                 # Sekunden bis zur Antwort auf tools/call
        self.kopf: dict = {}
        self.seiten: dict = {}           # GET: Pfad → JSON-Antwort (Angaben zur Anmeldung)
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _raus(self, code, body=b"", art="application/json", **kopf):
                self.send_response(code)
                for k, v in kopf.items():
                    self.send_header(k.replace("_", "-"), v)
                if body:
                    self.send_header("Content-Type", art)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                fake.anfragen.append({"art": "GET", "pfad": self.path, "kopf": dict(self.headers), "msg": {}})
                d = fake.seiten.get(self.path)
                self._raus(404) if d is None else self._raus(200, json.dumps(d).encode())

            def do_DELETE(self):
                fake.anfragen.append({"art": "DELETE", "pfad": self.path, "kopf": dict(self.headers), "msg": {}})
                fake.sitzungen.discard(self.headers.get("Mcp-Session-Id"))
                self._raus(200)

            def do_POST(self):
                roh = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                msg = json.loads(roh)
                fake.anfragen.append({"art": "POST", "pfad": self.path, "kopf": dict(self.headers), "msg": msg})
                if fake.weiter_zu and self.path != fake.weiter_zu:
                    return self._raus(307, Location=fake.weiter_zu)
                if fake.status:
                    return self._raus(fake.status[0], fake.status[1].encode(), "text/html", **fake.kopf)
                if fake.key and self.headers.get("Authorization") != fake.key:
                    return self._raus(401, **fake.kopf)
                m, extra = msg.get("method"), {}
                if m == "initialize":
                    sid = f"sitzung-{len(fake.anfragen)}"
                    fake.sitzungen.add(sid)
                    extra = {"Mcp_Session_Id": sid}
                    res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "netz"}}
                elif self.headers.get("Mcp-Session-Id") not in fake.sitzungen:
                    return self._raus(404)
                elif "id" not in msg or "method" not in msg:
                    return self._raus(202)
                elif m == "tools/list":
                    res = {"tools": TOOLS}
                elif m == "tools/call":
                    t = msg["params"]["arguments"].get("text", "")
                    ende = time.time() + fake.pause
                    while time.time() < ende:
                        time.sleep(0.05)
                    res = {"content": [{"type": "text", "text": f"ECHO {t} {self.headers.get('Authorization') or ''}".strip()}]}
                else:
                    return self._raus(200, json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {
                        "code": -32601, "message": "kenne ich nicht"}}).encode())
                antwort = {"jsonrpc": "2.0", "id": msg["id"], "result": res}
                if not fake.strom:
                    return self._raus(200, json.dumps(antwort).encode(), **extra)
                teile = [": Kommentar\n\n",
                         'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n',
                         'data: {"jsonrpc":"2.0","id":"srv-1","method":"ping"}\n\n',
                         "id: 7\r\nevent: message\r\n" + "".join(f"data: {z}\r\n" for z in
                                                                 json.dumps(antwort, indent=1).split("\n")) + "\r\n"]
                self.send_response(200)
                for k, v in extra.items():
                    self.send_header(k.replace("_", "-"), v)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Connection", "close")
                self.end_headers()
                for x in teile:
                    self.wfile.write(x.encode())
                    self.wfile.flush()
                self.close_connection = True

        class S(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *a):          # getrennte Verbindungen sind hier Absicht
                pass
        self.httpd = S(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def methoden(self):
        return [a["msg"].get("method") or a["art"] for a in self.anfragen]

    def warte(self, methode, sek=5):
        ende = time.time() + sek
        while time.time() < ende:
            if methode in self.methoden():
                return True
            time.sleep(0.02)
        return False

    def zu(self):
        self.httpd.shutdown()
        self.httpd.server_close()
