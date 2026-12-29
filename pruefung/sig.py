import json, os, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "/home/claude/ai-code-assistant/pruefung")
import schein
from klient import Klient, projekt
SIG = getattr(signal, sys.argv[1]); PORT = int(sys.argv[2])
B = Path(f"/tmp/w/sig{PORT}"); B.mkdir(exist_ok=True); URL = schein.start(PORT + 1000)
P = projekt(B / "p", {"srv.py": f"import time\nprint('laeuft', flush=True)\ntime.sleep(400 + {PORT})\n"})
K = Klient(B, P, {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "permission_mode": "alles", "language": "de", "num_ctx": 16384, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie"}, port=PORT)
r = K.auftrag("Starte: WERKZEUGE=" + json.dumps([["start_program", {"command": "python3 srv.py"}]]) + "ENDE")
print(r["text"][:600], r["schritte"], r["hinweise"], [f["kind"] for f in r["fragen"]])
def da(): return subprocess.run(f"ps -eo pid,args | grep '{B}\\|srv.py' | grep -v grep | grep -v sig.py", shell=True, capture_output=True, text=True).stdout
print([e for e in r['ev'] if e['type'].startswith('program')][-2:]); print(subprocess.run('ps -eo pid,ppid,args | tail -12', shell=True, capture_output=True, text=True).stdout)
print("vorher:\n" + da()); K.p.send_signal(SIG); time.sleep(6); print(sys.argv[1], "Exit", K.p.poll(), "\nnachher:\n" + da()); subprocess.run("pkill -f srv.py", shell=True); os._exit(0)
