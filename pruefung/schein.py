"""Nachgestelltes Ollama: ERGEBNIS nach Stichwort."""
import json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ANFRAGEN = []
VOLL = []

def antwort(msgs, tools):
    names = [t['function']['name'] for t in tools or []]
    ui = max((i for i, m in enumerate(msgs) if m['role'] == 'user' and not str(m['content']).startswith('[AI Code')), default=0)
    u = str(msgs[ui]['content']); nach = [m for m in msgs[ui + 1:] if m['role'] == 'tool']; n = len(nach)
    call = lambda name, **a: dict(tool_calls=[{"function": {"name": name, "arguments": a}}])
    if 'LANGSAM' in u: return dict(content="Wort " * 60, slow=.1)
    m = re.search(r'WERKZEUGE=(\[.*\])ENDE', u, re.S)        # Folge von Werkzeugaufrufen, vom Test vorgegeben
    if m:
        folge = json.loads(m[1])
        if n < len(folge): return call(folge[n][0], **folge[n][1])
        return dict(content='Fertig. Letztes Ergebnis: ' + str(nach[-1]['content'])[:3000])
    return dict(content='Antwort auf: ' + u[:60].replace('\n', ' '))

class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(s, *a): pass
    def j(s, o, c=200):
        b = json.dumps(o).encode(); s.send_response(c); s.send_header('Content-Type', 'application/json'); s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)
    M = [{"name": "qwen3.5:9b", "model": "qwen3.5:9b", "size": 6600000000, "modified_at": "2026-12-01T00:00:00Z", "digest": "a", "details": {"parameter_size": "9B", "quantization_level": "Q4_K_M", "family": "qwen"}}]
    def do_GET(s):
        if s.path == '/api/version': return s.j({"version": "0.31.0"})
        if s.path == '/api/tags': return s.j({"models": s.M})
        if s.path == '/api/ps': return s.j({"models": [{"name": "qwen3.5:9b", "model": "qwen3.5:9b", "size": 7000000000, "size_vram": 7000000000, "context_length": 16384}]})
        s.j({}, 404)
    def do_POST(s):
        b = json.loads(s.rfile.read(int(s.headers.get('Content-Length') or 0)) or '{}')
        if s.path == '/api/show': return s.j({"capabilities": ["completion", "tools"], "model_info": {"qwen.context_length": 131072}, "details": {}})
        if s.path == '/api/generate': return s.j({"response": "", "done": True, "eval_count": 40, "eval_duration": 1000000000})
        if s.path != '/api/chat': return s.j({}, 404)
        if not b.get('stream'): return s.j({"message": {"role": "assistant", "content": ""}, "done": True})
        ANFRAGEN.append(b['messages'][-1]); VOLL.append(b)
        a = antwort(b['messages'], b.get('tools'))
        s.send_response(200); s.send_header('Content-Type', 'application/x-ndjson'); s.send_header('Connection', 'close'); s.end_headers()
        def z(o): s.wfile.write((json.dumps(o) + '\n').encode()); s.wfile.flush()
        try:
            for w in re.findall(r'\S+\s*|\s+', a.get('content', '')):
                z({"message": {"role": "assistant", "content": w}, "done": False}); time.sleep(a.get('slow', 0))
            if a.get('tool_calls'): z({"message": {"role": "assistant", "content": "", "tool_calls": a['tool_calls']}, "done": False})
            z({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 500, "eval_count": 50, "eval_duration": 1000000000, "prompt_eval_duration": 100000000})
        except OSError: pass
        s.close_connection = True

def start(port=11434):
    s = ThreadingHTTPServer(('127.0.0.1', port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{s.server_address[1]}'
if __name__ == '__main__':
    print(start(int(sys.argv[1]) if len(sys.argv) > 1 else 11434), flush=True)
    while True: time.sleep(60)
