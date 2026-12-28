"""Nur zum Messen: /submit und /precheck an echten Adaptern. Veröffentlicht nichts."""
import json, os, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kern import backends, github  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.backends import make_backend  # noqa: E402
from kern.config import Settings, data_dir  # noqa: E402
from kern.plugins.iobroker import aufnahme  # noqa: E402
from kern.project import Project  # noqa: E402

backends._post_stream.__defaults__ = (3600,)
root, text, modell, teile = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
github.GitHub.vorschlagen = lambda self, *a: (print("WUERDE VEROEFFENTLICHEN", a[0], a[1], a[3:6], a[6], sep="\n"), {"number": 0, "html_url": "x"})[1]
if teile:
    alle = aufnahme.portionen
    aufnahme.portionen = lambda a, n: [alle(a, n)[i] for i in (3, 0)]
st = Settings(data_dir() / "e.json")
st.values.update(model=modell, num_ctx=16384, ctx_auto=False, permission_mode="alles")
p = Project(str(Path(root).resolve())); p.refresh()
t0 = time.monotonic()


def emit(e):
    if e["type"] == "permission":
        print("KARTE", json.dumps({k: str(v)[:1500] for k, v in e.items()}, ensure_ascii=False), flush=True)
        threading.Timer(0.1, ag.answer_permission, (e["id"], "ja")).start()
    elif e["type"] in ("step_start", "step_progress", "step_end", "turn_end"):
        print(int(time.monotonic() - t0), e["type"], json.dumps({k: str(v)[:5000] for k, v in e.items() if k in ("label", "text", "summary", "ok", "detail", "error")}, ensure_ascii=False), flush=True)


ag = Agent(p, make_backend(st), st, emit)
gh = github.GitHub(os.environ["GH_TOKEN"])
ag.toolbox._github = lambda: gh
ag.run_turn(text)
print("ANTWORT\n" + str(ag.history[-1]["content"]))
for f in (data_dir() / "iobroker").glob("*.md"):
    print("BERICHT\n" + f.read_text(encoding="utf-8"))
