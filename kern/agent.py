"""Die Agenten-Schleife: planen → Werkzeuge nutzen → prüfen → antworten."""
from __future__ import annotations

import json
import platform
import re
import threading
import time
import uuid
from typing import Callable

from .backends import BackendError, Cancelled, ToolsUnsupported
from .config import data_dir
from .project import Project
from .tools import TOOL_NAMES, TOOL_SPECS, Toolbox, ToolResult, decode_text, tool_label

CHARS_PER_TOKEN = 3.2

SYSTEM_PROMPT = """You are AI Code Assistant, a fast local coding assistant working directly inside the user's software project.

Rules:
- Answer in the user's language (usually German). Be concise.
- Work autonomously with the tools: locate code with find_symbol or search, read only what you need (use line ranges for big files), make small precise edits with edit_file, create files with write_file.
- After changing code, verify it when possible (run the tests or a build with run_command).
- Never invent files, functions or APIs. Check with the tools first.
- Do not repeat whole files in your answer; the user sees your edits as diffs.
- When the task is done, answer with a short summary (what was wrong / what you changed / test result). The final answer contains no tool call.
- Ask before destructive or very large changes.

Environment: {os}. Project folder: {name}. {tests}
{github}

Project map (files with declarations and line numbers; the rest can be found with search):
{map}
"""

TEXT_TOOL_PROMPT = """
# Tools
To use a tool, write exactly this (one block per call, valid JSON):
<tool_call>
{{"name": "TOOL_NAME", "arguments": {{...}}}}
</tool_call>
Then stop and wait. Results arrive in <tool_result> blocks. Available tools:
{tools}

Example – user: "Fix the bug in parse_date"
assistant:
<tool_call>
{{"name": "find_symbol", "arguments": {{"name": "parse_date"}}}}
</tool_call>
Never describe an edit in prose instead of making it.

# Editing files (preferred, no JSON needed)
After reading a file, change it with one or more blocks like this:
path/to/file.py
<<<<<<< SEARCH
exact existing lines (copied from read_file, without line numbers)
=======
new lines
>>>>>>> REPLACE
An empty SEARCH part creates a new file.
"""

_SR_RE = re.compile(
    r"<<<<<<< ?SEARCH[^\n]*\n(.*?)\n?=======[^\n]*\n(.*?)\n?>>>>>>> ?REPLACE", re.DOTALL)
_PATHISH = re.compile(r"^[\w./\\-]+\.[\w]+$|^[\w./\\-]*/[\w.-]+$")

ACTION_WORDS = re.compile(
    r"\b(fix|repair|change|implement|add|create|write|refactor|rename|update|remove|delete|"
    r"reparier\w*|behebe?\w*|änder\w*|implementier\w*|füg\w*|erstell\w*|schreib\w*|"
    r"ergänz\w*|benenn\w*|entfern\w*|lösch\w*|korrigier\w*|pass\w* an|bau\w*)\b", re.IGNORECASE)

CREATE_WORDS = re.compile(
    r"\b(create|write|new|generate|make|build|erstell\w*|schreib\w*|neue?[nrs]?|anleg\w*|leg\w* an|"
    r"generier\w*|programmier\w*|bau\w*)\b", re.IGNORECASE)
_FENCE_RE = re.compile(r"```([\w+#.-]*)[^\n]*\n(.*?)```", re.DOTALL)
_FILENAME_RE = re.compile(r"(?<![\w/\\.-])([\w-]+(?:/[\w-]+)*\.[A-Za-z0-9]{1,5})\b")
_LANG_EXT = {
    "python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "typescript": ".ts", "ts": ".ts",
    "html": ".html", "css": ".css", "powershell": ".ps1", "ps1": ".ps1", "ps": ".ps1",
    "bash": ".sh", "sh": ".sh", "shell": ".sh", "bat": ".bat", "batch": ".bat", "cmd": ".bat",
    "vba": ".bas", "vb": ".bas", "vbnet": ".vb", "vbscript": ".vbs", "java": ".java", "csharp": ".cs",
    "cs": ".cs", "c#": ".cs", "go": ".go", "rust": ".rs", "rs": ".rs", "ruby": ".rb", "php": ".php",
    "lua": ".lua", "sql": ".sql", "json": ".json", "yaml": ".yaml", "yml": ".yaml", "c": ".c", "cpp": ".cpp",
    "c++": ".cpp", "kotlin": ".kt", "swift": ".swift",
}
_DEFAULT_NAME = {".py": "script.py", ".js": "script.js", ".ts": "script.ts", ".ps1": "script.ps1",
                 ".sh": "script.sh", ".bat": "script.bat", ".bas": "Modul1.bas", ".vbs": "script.vbs",
                 ".html": "index.html", ".css": "style.css", ".sql": "abfrage.sql"}
_SHELL_LANGS = {"sh", "bash", "shell", "cmd", "console", "powershell", "ps1", "ps", "bat", "batch", ""}


def extract_code_file(answer: str) -> tuple[str, str] | None:
    """Findet im Antworttext den Hauptcode-Block und einen passenden Dateinamen.

    Kleine Modelle zeigen neuen Code oft nur im Chat, statt write_file aufzurufen. Dann
    speichert AI Code Assistant ihn selbst – ohne weiteren (langsamen) Modellaufruf.
    """
    blocks = []
    for m in _FENCE_RE.finditer(answer):
        lang, code = m.group(1).lower(), m.group(2)
        n = code.strip().count("\n") + 1
        if lang in _SHELL_LANGS and n <= 2:
            continue   # Befehl zum Ausführen, kein Dateiinhalt
        blocks.append((len(code), lang, code))
    if not blocks:
        return None
    _, lang, code = max(blocks)
    if code.strip().count("\n") < 2:
        return None
    ext = _LANG_EXT.get(lang)
    names = [n for n in _FILENAME_RE.findall(_FENCE_RE.sub(" ", answer))
             if not n.lower().startswith(("www.", "http"))]
    name = next((n for n in names if ext and n.lower().endswith(ext)), None)
    if name is None and not ext and names:
        cand = names[0]
        if "." + cand.rsplit(".", 1)[-1].lower() in set(_LANG_EXT.values()):
            name = cand
    if name is None and ext == ".py":
        m = re.search(r"^def ([A-Za-z_]\w*)", code, re.MULTILINE)
        if m and not m.group(1).startswith("_"):
            name = m.group(1) + ".py"
    if name is None and ext:
        name = _DEFAULT_NAME.get(ext, "neu" + ext)
    if name is None:
        return None
    return name, code if code.endswith("\n") else code + "\n"


def _tools_for_text() -> str:
    lines = []
    for t in TOOL_SPECS:
        f = t["function"]
        params = ", ".join(f"{k}" + ("" if k in f["parameters"]["required"] else "?")
                           for k in f["parameters"]["properties"])
        lines.append(f"- {f['name']}({params}): {f['description']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Textprotokoll
_CALL_RE = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|$)", re.DOTALL)
_THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)


def parse_text_tool_calls(content: str) -> list[dict]:
    calls = []
    for m in _CALL_RE.finditer(content or ""):
        raw = m.group(1).strip()
        raw = re.sub(r"^```(json)?|```$", "", raw).strip()
        if not raw:
            continue
        obj = _loose_json(raw)
        if not isinstance(obj, dict):
            continue
        name = obj.get("name") or obj.get("tool") or ""
        args = obj.get("arguments", obj.get("parameters", {}))
        if isinstance(args, str):
            args = _loose_json(args) or {"_raw": args}
        if name:
            calls.append({"id": uuid.uuid4().hex[:8], "name": name, "arguments": args or {}})
    return calls


def parse_search_replace(content: str) -> list[dict]:
    """Liest SEARCH/REPLACE-Blöcke (Format ohne JSON-Maskierung) als edit_file-Aufrufe."""
    calls = []
    for m in _SR_RE.finditer(content or ""):
        before = content[:m.start()].rstrip("\n").split("\n")[-4:]
        path = ""
        for ln in reversed(before):
            cand = ln.strip().strip("`*:# ").strip()
            if cand.lower().startswith(("file:", "datei:")):
                cand = cand.split(":", 1)[1].strip()
            if _PATHISH.match(cand):
                path = cand
                break
        if not path:
            continue
        old, new = m.group(1), m.group(2)
        if old.strip():
            calls.append({"id": uuid.uuid4().hex[:8], "name": "edit_file", "_sr": True,
                          "arguments": {"path": path, "old_text": old, "new_text": new}})
        else:
            calls.append({"id": uuid.uuid4().hex[:8], "name": "write_file", "_sr": True,
                          "arguments": {"path": path, "content": new + ("\n" if not new.endswith("\n") else "")}})
    return calls


def strip_search_replace(content: str) -> str:
    c = _SR_RE.sub("", content or "")
    c = re.sub(r"```[\w]*\s*```", "", c)
    lines = [ln for ln in c.split("\n") if not _PATHISH.match(ln.strip().strip("`*:# "))]
    return "\n".join(lines).strip()


_BARE_RE = re.compile(r'\{\s*"(name|tool)"\s*:')


def parse_bare_tool_calls(content: str, names: set[str]) -> list[dict]:
    """Manche Modelle schreiben den JSON-Aufruf ohne <tool_call>-Markierung."""
    calls = []
    pos = 0
    for m in _BARE_RE.finditer(content or ""):
        if m.start() < pos:
            continue
        obj = _loose_json(content[m.start():])
        if not isinstance(obj, dict):
            continue
        name = obj.get("name") or obj.get("tool")
        if name not in names:
            continue
        args = obj.get("arguments", obj.get("parameters", {}))
        if isinstance(args, str):
            args = _loose_json(args) or {"_raw": args}
        calls.append({"id": uuid.uuid4().hex[:8], "name": name, "arguments": args or {}})
        pos = m.start() + len(json.dumps(obj)) - 5
    return calls


def strip_bare_calls(content: str) -> str:
    out, pos = [], 0
    for m in _BARE_RE.finditer(content or ""):
        if m.start() < pos:
            continue
        obj = _loose_json(content[m.start():])
        if not isinstance(obj, dict):
            continue
        # Ende des Objekts suchen
        depth, end = 0, m.start()
        in_str = esc = False
        for i in range(m.start(), len(content)):
            ch = content[i]
            if in_str:
                if esc: esc = False
                elif ch == "\\": esc = True
                elif ch == '"': in_str = False
            elif ch == '"': in_str = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        else:
            end = len(content)
        out.append(content[pos:m.start()])
        pos = end
    out.append(content[pos:])
    return re.sub(r"```(json)?\s*```", "", "".join(out)).strip()


def _loose_json(s: str):
    try:
        return json.loads(s)
    except ValueError:
        pass
    # häufig: abschließende Klammer fehlt oder zusätzlicher Text danach
    start = s.find("{")
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(s[start:i + 1])
                except ValueError:
                    return None
    try:
        return json.loads(s[start:] + "}" * depth)
    except ValueError:
        return None


def clean_text(content: str) -> str:
    c = _THINK_RE.sub("", content or "")
    c = _CALL_RE.sub("", c)
    return c.strip()


class StreamFilter:
    """Leitet gestreamten Text weiter, blendet aber <tool_call>- und <think>-Blöcke aus."""

    TAGS = {"<tool_call>": "</tool_call>", "<think>": "</think>"}

    def __init__(self, out: Callable[[str], None]):
        self.out = out
        self.buf = ""
        self.closing: str | None = None

    def feed(self, s: str):
        self.buf += s
        while self.buf:
            if self.closing:
                i = self.buf.find(self.closing)
                if i < 0:
                    self.buf = self.buf[-len(self.closing):]
                    return
                self.buf = self.buf[i + len(self.closing):]
                self.closing = None
                continue
            i = self.buf.find("<")
            if i < 0:
                self.out(self.buf)
                self.buf = ""
                return
            if i > 0:
                self.out(self.buf[:i])
                self.buf = self.buf[i:]
            for open_tag, close_tag in self.TAGS.items():
                if self.buf.startswith(open_tag):
                    self.buf = self.buf[len(open_tag):]
                    self.closing = close_tag
                    break
            else:
                if any(t.startswith(self.buf) for t in self.TAGS):
                    return   # möglicherweise Anfang eines Tags – auf mehr Text warten
                self.out(self.buf[0])
                self.buf = self.buf[1:]

    def flush(self):
        if self.buf and not self.closing:
            self.out(self.buf)
        self.buf = ""


# ---------------------------------------------------------------- Agent
class Agent:
    def __init__(self, project: Project, backend, settings, emit: Callable[[dict], None]):
        self.project = project
        self.backend = backend
        self.settings = settings
        self.emit = emit
        self.history: list[dict] = []
        self.system: str | None = None
        self.native_tools = settings["tool_mode"] != "text" and not (
            settings["tool_mode"] == "auto" and backend.name == "openai")
        self._stop = False
        self._pending: dict[str, dict] = {}
        self.toolbox = Toolbox(project, settings, self._ask, lambda: self._stop, require_read=True)
        self.turn_changes: dict[str, object] = {}
        self.seen_reads: dict[tuple, int] = {}
        self._inlined: dict[str, str] = {}   # Pfad -> Digest des bereits mitgeschickten Inhalts
        self._digests = {p: e.digest for p, e in project.files.items()}
        self.busy = False
        self.turn_id = ""
        self.session_stats = {"turns": 0, "prompt_tokens": 0, "completion_tokens": 0,
                              "prompt_ms": 0.0, "gen_ms": 0.0, "tool_ms": 0.0, "total_ms": 0.0,
                              "reread_chars": 0, "read_chars": 0, "prompt_chars": 0}

    # ---------- Steuerung ----------
    def stop(self):
        self._stop = True
        for p in self._pending.values():
            p["answer"] = "nein"
            p["event"].set()

    def answer_permission(self, pid: str, answer: str) -> bool:
        p = self._pending.get(pid)
        if not p:
            return False
        p["answer"] = answer
        p["event"].set()
        return True

    def _ask(self, kind: str, detail: dict) -> str:
        if self._stop:
            return "nein"
        pid = uuid.uuid4().hex[:10]
        ev = threading.Event()
        self._pending[pid] = {"event": ev, "answer": "nein"}
        self.emit({"type": "permission", "id": pid, "turn": self.turn_id, "kind": kind, **detail})
        ev.wait()
        ans = self._pending.pop(pid)["answer"]
        self.emit({"type": "permission_done", "id": pid, "answer": ans})
        return ans

    def undo(self, turn_id: str) -> list[str]:
        cs = self.turn_changes.get(turn_id)
        if not cs:
            return []
        files = cs.undo(self.project)
        self.project.refresh()
        self.history.append({"role": "user", "content":
                             f"[Note: the user undid your changes to: {', '.join(files)}]"})
        return files

    # ---------- Prompt ----------
    def _build_system(self):
        num_ctx = int(self.settings["num_ctx"])
        budget = int(min(20000, num_ctx * 0.22 * CHARS_PER_TOKEN))
        test = self.project.detect_test_command()
        s = SYSTEM_PROMPT.format(
            os=platform.system(), name=self.project.root.name,
            tests=f"Test command: `{test}`." if test else "No test command detected.",
            github=("GitHub: connected. Use the github_* tools for the user's repositories; git push/pull "
                    "via run_command is authenticated automatically." if self.settings.get("github_token")
                    else "GitHub: not connected (the user can connect it in the settings)."),
            map=self.project.repo_map(budget))
        if not self.native_tools:
            s += TEXT_TOOL_PROMPT.format(tools=_tools_for_text())
        self.system = s

    def request_prefix(self) -> tuple[list[dict], list | None]:
        """Der feste Anfang jeder Anfrage: Anweisungen + Werkzeugliste."""
        if self.system is None:
            self._build_system()
        return [{"role": "system", "content": self.system}], (TOOL_SPECS if self.native_tools else None)

    def warmup(self):
        """Modell mit richtiger Kontextgröße laden und den festen Anfang schon einmal lesen lassen."""
        model = self.settings["model"]
        if not model or self.busy:
            return
        msgs, tools = self.request_prefix()
        self.backend.warmup(model, int(self.settings["num_ctx"]),
                            msgs + [{"role": "user", "content": "ok"}], tools)

    def _switch_to_text_mode(self):
        self.native_tools = False
        self._build_system()
        conv = []
        for m in self.history:
            if m["role"] == "assistant" and m.get("tool_calls"):
                calls = "".join(f"\n<tool_call>\n{json.dumps({'name': c['name'], 'arguments': c['arguments']}, ensure_ascii=False)}\n</tool_call>"
                                for c in m["tool_calls"])
                conv.append({"role": "assistant", "content": (m.get("content") or "") + calls})
            elif m["role"] == "tool":
                conv.append({"role": "user", "content": f"<tool_result name=\"{m.get('name')}\">\n{m['content']}\n</tool_result>"})
            else:
                conv.append(m)
        self.history = conv

    def _context_hint(self, text: str) -> str:
        """Kleine, anfragebezogene Ergänzung – hängt an der Nutzernachricht, damit der
        System-Prompt stabil bleibt und der Prompt-Cache des Modells greift."""
        parts = []
        changed = []
        for p, e in self.project.files.items():
            if self._digests.get(p) != e.digest:
                changed.append(p)
        removed = [p for p in self._digests if p not in self.project.files]
        self._digests = {p: e.digest for p, e in self.project.files.items()}
        if changed or removed:
            lst = changed[:15] + [f"{p} (deleted)" for p in removed[:5]]
            parts.append("Files changed since the last message: " + ", ".join(lst))
        terms = {t for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", text)}
        hits = []
        for t in sorted(terms):
            for path, ln, decl in self.project.find_symbol(t, limit=6, ignore_case=True):
                hits.append(f"{path}:{ln}: {decl}")
        hits = list(dict.fromkeys(hits))[:20]
        if hits:
            parts.append("Possibly relevant declarations:\n" + "\n".join(hits))
        parts += self._inline_files(text)
        return ("\n\n[auto context]\n" + "\n\n".join(parts)) if parts else ""

    def _inline_files(self, text: str) -> list[str]:
        """Dateiinhalte direkt mitschicken, statt das Modell erst lesen zu lassen.

        * Dateien, die der Nutzer nennt (Name oder Pfad), bis 8.000 Zeichen.
        * Ist das ganze Projekt klein, alle Textdateien.
        Das spart je einen Modellaufruf (Werkzeug read_file) und verhindert, dass ein kleines
        Modell behauptet, es könne die Datei nicht sehen.
        """
        budget = min(16000, int(int(self.settings["num_ctx"]) * CHARS_PER_TOKEN * 0.2))
        files = self.project.files
        low = text.lower()
        wanted = [p for p in files if p.lower() in low or p.rsplit("/", 1)[-1].lower() in low]
        small = [p for p, e in files.items() if e.size <= 8000]
        if len(small) == len(files) and 0 < sum(files[p].size for p in small) <= budget and len(files) <= 12:
            wanted += sorted(small)
        out, used = [], 0
        for p in dict.fromkeys(wanted):
            e = files[p]
            if self._inlined.get(p) == e.digest or e.size > 8000 or used + e.size > budget:
                continue
            try:
                content, _enc = decode_text((self.project.root / p).read_bytes())
            except OSError:
                continue
            if "\x00" in content:
                continue   # Binärdatei
            used += len(content)
            self._inlined[p] = e.digest
            self.toolbox.seen_files.add(p)
            out.append(f"Current content of {p}:\n```\n{content.rstrip()}\n```")
        return out

    def _fit_history(self) -> list[dict]:
        num_ctx = int(self.settings["num_ctx"])
        budget = int(num_ctx * CHARS_PER_TOKEN * 0.8) - len(self.system or "") - 6000

        def size():
            return sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls", ""))) for m in self.history)

        if size() > budget:
            # 1) alte Werkzeug-Ergebnisse kürzen (dauerhaft, damit der Präfix danach stabil bleibt)
            tool_idx = [i for i, m in enumerate(self.history)
                        if m["role"] == "tool" or (m["role"] == "user" and m["content"].startswith("<tool_result"))]
            for i in tool_idx[:-3]:
                c = self.history[i]["content"]
                if len(c) > 400:
                    self.history[i] = {**self.history[i], "content": c[:300] + "\n[… shortened to save context]"}
                if size() <= budget:
                    break
        while size() > budget and len(self.history) > 2:
            # 2) älteste Runden entfernen (bis zur nächsten echten Nutzernachricht)
            self.history.pop(0)
            while self.history and not (self.history[0]["role"] == "user"
                                        and not self.history[0]["content"].startswith("<tool_result")):
                self.history.pop(0)
        return self.history

    # ---------- Hauptschleife ----------
    def run_turn(self, text: str):
        self.busy = True
        self._stop = False
        self.turn_id = uuid.uuid4().hex[:8]
        tid = self.turn_id
        t_start = time.perf_counter()
        calls_stats, tool_stats = [], []
        error = None
        self.toolbox.changes = type(self.toolbox.changes)()
        self.toolbox.read_log = []
        self.emit({"type": "turn_start", "turn": tid, "text": text})
        try:
            idx = self.project.refresh()
            if self.system is None:
                self._build_system()
            self.history.append({"role": "user", "content": text + self._context_hint(text)})
            model = self.settings["model"]
            if not model:
                raise BackendError("Kein Modell ausgewählt.")
            signatures: dict[str, int] = {}
            edits_done = repeats = 0
            nudged = False
            action_nudges = 0 if ACTION_WORDS.search(text) else 1
            wants_new = bool(CREATE_WORDS.search(text))
            acted = False          # etwas außerhalb der Dateien getan (z. B. GitHub-Repo angelegt)
            test_cmd = self.project.detect_test_command()
            auto_checks = 0
            unverified = False
            final = False
            for _step in range(int(self.settings["max_steps"])):
                if self._stop:
                    raise Cancelled()
                msgs = [{"role": "system", "content": self.system}] + self._fit_history()
                prompt_chars = sum(len(m.get("content") or "") for m in msgs)
                filt = StreamFilter(lambda d: self.emit({"type": "text", "turn": tid, "delta": d}))
                try:
                    res = self.backend.chat(model, msgs, TOOL_SPECS if self.native_tools else None,
                                            int(self.settings["num_ctx"]), filt.feed, lambda: self._stop)
                except ToolsUnsupported:
                    if self.native_tools and self.settings["tool_mode"] == "auto":
                        self._switch_to_text_mode()
                        continue
                    raise
                filt.flush()
                if not res.completion_tokens and (res.content or res.tool_calls):
                    # Server liefert keine Zählung → grob schätzen
                    res.completion_tokens = int((len(res.content) + len(json.dumps(res.tool_calls))) / CHARS_PER_TOKEN)
                if res.prompt_tokens is None or (res.prompt_tokens == 0 and prompt_chars):
                    res.prompt_tokens = int(prompt_chars / CHARS_PER_TOKEN)
                calls_stats.append({"prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
                                    "prompt_ms": res.prompt_ms, "gen_ms": res.gen_ms, "total_ms": res.total_ms,
                                    "load_ms": res.load_ms, "prompt_chars": prompt_chars})
                calls = res.tool_calls or parse_text_tool_calls(res.content)
                visible = clean_text(res.content)
                if not calls:
                    calls = parse_search_replace(res.content)
                    if calls:
                        visible = strip_search_replace(visible)
                        self.emit({"type": "text_replace", "turn": tid, "text": visible})
                if not calls:
                    calls = parse_bare_tool_calls(res.content, TOOL_NAMES)
                    if calls:
                        visible = strip_bare_calls(visible)
                        self.emit({"type": "text_replace", "turn": tid, "text": visible})
                if not calls:
                    if not visible and not nudged:
                        nudged = True
                        self.history.append({"role": "user", "content":
                                             "Please continue: call a tool or give the final answer."})
                        continue
                    if action_nudges < 1 and not self.toolbox.changes.originals and not acted:
                        found = extract_code_file(visible) if wants_new else None
                        if found and found[0] not in self.project.files:
                            # Das Modell hat neuen Code nur im Chat gezeigt: AI Code Assistant speichert ihn selbst.
                            action_nudges = 1
                            self.history.append({"role": "assistant", "content": visible})
                            self.emit({"type": "text_end", "turn": tid})
                            r = self._run_step(tid, "write_file", {"path": found[0], "content": found[1]}, tool_stats)
                            if r.ok:
                                self.emit({"type": "notice", "turn": tid, "text":
                                           f"AI Code Assistant hat den Code als Datei {found[0]} gespeichert."})
                                self.history.append({"role": "user", "content":
                                                     f"[AI Code Assistant saved the code from your answer as {found[0]}.]"})
                            final = True
                            break
                        # Änderungsauftrag, aber nichts geändert: einmal zur Umsetzung auffordern
                        action_nudges += 1
                        msg = ("You only showed the code in the chat. Create the file now with write_file "
                               "(path and full content). Do not print the code again."
                               if wants_new else
                               "You have not changed any file yet. Do not just describe the change: apply it now "
                               "with the tools (read_file, then edit_file with old_text copied exactly).")
                        self.history.append({"role": "assistant", "content": visible})
                        self.history.append({"role": "user", "content": msg})
                        self.emit({"type": "text_end", "turn": tid})
                        self.emit({"type": "notice", "turn": tid, "text": "Noch nichts geändert – AI Code Assistant setzt die Änderung jetzt um …"})
                        continue
                    if unverified and test_cmd and auto_checks < 2:
                        # Prüf-Sperre: AI Code Assistant testet selbst, statt der Behauptung des Modells zu glauben
                        auto_checks += 1
                        self.history.append({"role": "assistant", "content": visible})
                        self.emit({"type": "text_end", "turn": tid})
                        self.emit({"type": "notice", "turn": tid, "text": "AI Code Assistant prüft die Änderung selbst mit den Tests …"})
                        r = self._run_step(tid, "run_command", {"command": test_cmd}, tool_stats)
                        unverified = False
                        if "abgelehnt" in r.summary:
                            final = True
                            break
                        if r.ok:
                            self.history.append({"role": "user", "content":
                                                 f"[AI Code Assistant ran `{test_cmd}` after your change: all tests passed.]"})
                            self.emit({"type": "verified", "turn": tid, "ok": True, "summary": r.summary})
                            final = True
                            break
                        self.emit({"type": "verified", "turn": tid, "ok": False, "summary": r.summary})
                        if auto_checks >= 2:
                            self.history.append({"role": "user", "content": f"[Tests still failing]\n{r.text}"})
                            self.emit({"type": "notice", "turn": tid, "text":
                                       "Die Tests schlagen weiterhin fehl. Bitte Änderung prüfen oder rückgängig machen."})
                            final = True
                            break
                        self.history.append({"role": "user", "content":
                                             "The tests FAIL after your change. Real output:\n" + r.text +
                                             "\nRead the relevant code and fix it."})
                        continue
                    self.history.append({"role": "assistant", "content": visible})
                    self.emit({"type": "text_end", "turn": tid})
                    final = True
                    break
                extra_note = ""
                if self.native_tools:
                    self.history.append({"role": "assistant", "content": visible, "tool_calls": calls})
                else:
                    if calls[0].get("_sr"):
                        # SEARCH/REPLACE-Blöcke: alle ausführen, Originaltext im Verlauf behalten
                        self.history.append({"role": "assistant", "content": _THINK_RE.sub("", res.content).strip()})
                    else:
                        if len(calls) > 1:
                            # Kleine Modelle planen gern alle Schritte vorab (z. B. ändern, bevor sie gelesen
                            # haben). Im Textprotokoll daher immer nur den ersten Aufruf ausführen.
                            calls = calls[:1]
                            extra_note = ("\n(Only your first tool call was executed. Call one tool per message "
                                          "and wait for its result before deciding the next step.)")
                        c0 = calls[0]
                        call_txt = json.dumps({"name": c0["name"], "arguments": c0["arguments"]}, ensure_ascii=False)
                        self.history.append({"role": "assistant",
                                             "content": (visible + "\n" if visible else "") + f"<tool_call>\n{call_txt}\n</tool_call>"})
                self.emit({"type": "text_end", "turn": tid})
                text_results = []
                for c in calls:
                    if self._stop:
                        raise Cancelled()
                    state = "" if c["name"] in ("edit_file", "write_file") else f"#{edits_done}"
                    sig = c["name"] + json.dumps(c["arguments"], sort_keys=True) + state
                    signatures[sig] = signatures.get(sig, 0) + 1
                    sid = uuid.uuid4().hex[:8]
                    self.emit({"type": "step_start", "turn": tid, "step": sid, "tool": c["name"],
                               "label": tool_label(c["name"], c["arguments"])})
                    t0 = time.perf_counter()
                    if signatures[sig] > 2:
                        repeats += 1
                        r = ToolResult("You already ran exactly this call several times with the same result. "
                                       "Change your approach or give the final answer.", "Wiederholung übersprungen",
                                       ok=False)
                    else:
                        r = self.toolbox.run(c["name"], c["arguments"])
                        if r.ok and c["name"] in ("github_create_repo", "github_clone"):
                            acted = True
                        if r.ok and c["name"] in ("edit_file", "write_file"):
                            edits_done += 1
                            unverified = True
                        elif c["name"] == "run_command" and "abgelehnt" not in r.summary:
                            unverified = False
                    ms = (time.perf_counter() - t0) * 1000
                    tool_stats.append({"tool": c["name"], "ms": ms, "ok": r.ok})
                    self.emit({"type": "step_end", "turn": tid, "step": sid, "ok": r.ok, "summary": r.summary,
                               "detail": (r.detail or r.text)[:20000], "diff": r.diff[:20000], "ms": round(ms)})
                    if r.event:
                        self.emit({"turn": tid, **r.event})
                    if self.native_tools:
                        self.history.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                                             "content": r.text})
                    else:
                        text_results.append(f"<tool_result name=\"{c['name']}\">\n{r.text}\n</tool_result>")
                if text_results:
                    self.history.append({"role": "user", "content": "\n".join(text_results) + extra_note})
                if repeats >= 3:
                    self.emit({"type": "notice", "turn": tid, "text":
                               "AI Code Assistant wiederholt dieselben Schritte und kommt mit diesem Modell nicht weiter. "
                               "Tipp: ein größeres Modell wählen oder die Aufgabe genauer beschreiben."})
                    final = True
                    break
            if not final and not self._stop:
                self.emit({"type": "notice", "turn": tid,
                           "text": "Schrittlimit erreicht. Schreib „weiter“, damit AI Code Assistant fortfährt."})
        except Cancelled:
            error = "abgebrochen"
        except BackendError as e:
            error = str(e)
        except Exception as e:  # noqa: BLE001 – Fehler sichtbar machen statt abstürzen
            error = f"Interner Fehler: {type(e).__name__}: {e}"
        finally:
            files = self.toolbox.changes.summary(self.project)
            if files:
                self.turn_changes[tid] = self.toolbox.changes
                self.emit({"type": "changes", "turn": tid, "files": files})
            stats = self._record_stats(tid, t_start, calls_stats, tool_stats)
            try:  # letzter Verlauf zur Fehlersuche (bleibt lokal)
                with open(data_dir() / "letzter_verlauf.json", "w", encoding="utf-8") as f:
                    json.dump([{"role": "system", "content": self.system}] + self.history, f,
                              ensure_ascii=False, indent=1)
            except (OSError, TypeError):
                pass
            self.emit({"type": "turn_end", "turn": tid, "error": error, "stats": stats})
            self.busy = False

    def _run_step(self, tid, name, args, tool_stats):
        sid = uuid.uuid4().hex[:8]
        self.emit({"type": "step_start", "turn": tid, "step": sid, "tool": name, "label": tool_label(name, args)})
        t0 = time.perf_counter()
        r = self.toolbox.run(name, args)
        ms = (time.perf_counter() - t0) * 1000
        tool_stats.append({"tool": name, "ms": ms, "ok": r.ok})
        self.emit({"type": "step_end", "turn": tid, "step": sid, "ok": r.ok, "summary": r.summary,
                   "detail": (r.detail or r.text)[:20000], "diff": r.diff[:20000], "ms": round(ms)})
        if r.event:
            self.emit({"turn": tid, **r.event})
        return r

    # ---------- Messung (Phase 0) ----------
    def _record_stats(self, tid, t_start, calls, tools) -> dict:
        total_ms = (time.perf_counter() - t_start) * 1000
        reads = self.toolbox.read_log
        reread = 0
        for path, digest, chars in reads:
            key = (path, digest)
            if key in self.seen_reads:
                reread += chars
            self.seen_reads[key] = self.seen_reads.get(key, 0) + 1
        s = {
            "turn": tid,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "project": self.project.root.name,
            "model": self.settings["model"],
            "total_ms": round(total_ms),
            "model_calls": len(calls),
            "prompt_tokens": sum(c["prompt_tokens"] or 0 for c in calls),
            "completion_tokens": sum(c["completion_tokens"] or 0 for c in calls),
            "prompt_ms": round(sum(c["prompt_ms"] or 0 for c in calls)),
            "gen_ms": round(sum(c["gen_ms"] or 0 for c in calls)),
            "model_ms": round(sum(c["total_ms"] or 0 for c in calls)),
            "load_ms": round(sum(c.get("load_ms") or 0 for c in calls)),
            "tool_ms": round(sum(t["ms"] for t in tools)),
            "tool_calls": len(tools),
            "prompt_chars": sum(c["prompt_chars"] for c in calls),
            "read_chars": sum(r[2] for r in reads),
            "reread_chars": reread,
        }
        s["num_ctx"] = int(self.settings["num_ctx"])
        s["tool_mode"] = "nativ" if self.native_tools else "text"
        s["calls"] = [{"in": c["prompt_tokens"], "out": c["completion_tokens"],
                       "lesen_ms": round(c["prompt_ms"] or 0), "schreiben_ms": round(c["gen_ms"] or 0),
                       "laden_ms": round(c.get("load_ms") or 0), "gesamt_ms": round(c["total_ms"] or 0),
                       "zeichen": c["prompt_chars"]} for c in calls]
        gen_s = s["gen_ms"] / 1000
        s["tokens_per_s"] = round(s["completion_tokens"] / gen_s, 1) if gen_s > 0 else None
        ss = self.session_stats
        ss["turns"] += 1
        ss.setdefault("load_ms", 0)
        for k in ("prompt_tokens", "completion_tokens", "prompt_ms", "gen_ms", "tool_ms", "total_ms", "load_ms",
                  "reread_chars", "read_chars", "prompt_chars"):
            ss[k] += s[k]
        try:
            with open(data_dir() / "messungen.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return s
