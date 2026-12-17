"""Schein-Sprachserver für die Tests (V2): spricht genug LSP, um den Client zu prüfen.

* Verwendungen/Definition/Symbole: einfache Wortsuche in allen .py-Dateien des Projekts.
* Typfehler: jede Zeile mit „TYPFEHLER“ ist ein Fehler, „FEHLT_PAKET“ eine Meldung „Paket fehlt“ (wird ignoriert),
  „WARNUNG“ eine Warnung.
* Umgebung: SCHEIN_LANGSAM=Sekunden verzögert Antworten auf references; SCHEIN_STUMM=1 antwortet nie auf initialize.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = None
DOCS = {}


def send(msg):
    body = json.dumps(msg).encode("utf-8")
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    sys.stdout.buffer.flush()


def read():
    length = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        k, _, v = line.decode().partition(":")
        if k.lower() == "content-length":
            length = int(v)
    return json.loads(sys.stdin.buffer.read(length))


def to_path(uri):
    return Path(urllib.request.url2pathname(urllib.parse.unquote(urllib.parse.urlparse(uri).path)))


def text_of(path):
    uri = path.resolve().as_uri()
    if uri in DOCS:
        return DOCS[uri][1]
    return path.read_text(encoding="utf-8")


def files():
    return sorted(p for p in ROOT.rglob("*.py") if "__pycache__" not in p.parts)


def word_at(uri, pos):
    line = text_of(to_path(uri)).split("\n")[pos["line"]]
    for m in re.finditer(r"\w+", line):
        if m.start() <= pos["character"] <= m.end():
            return m.group(0)
    return ""


def loc(path, i, start, end):
    return {"uri": path.resolve().as_uri(),
            "range": {"start": {"line": i, "character": start}, "end": {"line": i, "character": end}}}


def publish(uri, version):
    diags = []
    for i, line in enumerate(DOCS[uri][1].split("\n")):
        for mark, sev, code, msg in (("TYPFEHLER", 1, "reportTyp", "Typ passt nicht"),
                                     ("FEHLT_PAKET", 1, "reportMissingImports", 'Import "x" could not be resolved'),
                                     ("WARNUNG", 2, "reportWarn", "nur eine Warnung")):
            if mark in line:
                diags.append({"range": {"start": {"line": i, "character": 0}, "end": {"line": i, "character": 1}},
                              "severity": sev, "code": code, "message": msg})
    send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
          "params": {"uri": uri, "version": version, "diagnostics": diags}})


def main():
    global ROOT
    while True:
        msg = read()
        if msg is None:
            return
        m, p, rid = msg.get("method"), msg.get("params") or {}, msg.get("id")
        if m == "initialize":
            if os.environ.get("SCHEIN_STUMM"):
                continue
            ROOT = to_path(p["rootUri"])
            send({"jsonrpc": "2.0", "id": rid, "result": {"capabilities": {
                "referencesProvider": True, "definitionProvider": True, "workspaceSymbolProvider": True}}})
        elif m == "initialized":
            # Server fragt zurück (wie pyright) und meldet Fortschritt beim Einlesen
            send({"jsonrpc": "2.0", "id": 900, "method": "workspace/configuration",
                  "params": {"items": [{"section": "python"}]}})
            send({"jsonrpc": "2.0", "method": "$/progress", "params": {"token": "t", "value": {"kind": "begin"}}})
            time.sleep(0.3)
            send({"jsonrpc": "2.0", "method": "$/progress", "params": {"token": "t", "value": {"kind": "end"}}})
        elif m == "textDocument/didOpen":
            d = p["textDocument"]
            DOCS[d["uri"]] = (d["version"], d["text"])
            publish(d["uri"], d["version"])
        elif m == "textDocument/didChange":
            d = p["textDocument"]
            DOCS[d["uri"]] = (d["version"], p["contentChanges"][-1]["text"])
            publish(d["uri"], d["version"])
        elif m == "textDocument/references":
            time.sleep(float(os.environ.get("SCHEIN_LANGSAM") or 0))
            word = word_at(p["textDocument"]["uri"], p["position"])
            res = []
            for f in files():
                for i, line in enumerate(text_of(f).split("\n")):
                    for mm in re.finditer(r"\b" + re.escape(word) + r"\b", line):
                        is_decl = re.search(r"\b(def|class)\s+" + re.escape(word) + r"\b", line)
                        if is_decl and not p["context"]["includeDeclaration"]:
                            continue
                        res.append(loc(f, i, mm.start(), mm.end()))
            send({"jsonrpc": "2.0", "id": rid, "result": res})
        elif m == "textDocument/definition":
            word = word_at(p["textDocument"]["uri"], p["position"])
            res = [loc(f, i, 0, 1) for f in files() for i, line in enumerate(text_of(f).split("\n"))
                   if re.search(r"\b(def|class)\s+" + re.escape(word) + r"\b", line)]
            send({"jsonrpc": "2.0", "id": rid, "result": res[:1]})
        elif m == "workspace/symbol":
            q = p["query"]
            res = [{"name": q, "kind": 6, "location": loc(f, i, 0, 1)} for f in files()
                   for i, line in enumerate(text_of(f).split("\n"))
                   if re.search(r"(\bdef\s+|self\.)" + re.escape(q) + r"\b\s*[(=]", line)]
            send({"jsonrpc": "2.0", "id": rid, "result": res})
        elif m == "shutdown":
            send({"jsonrpc": "2.0", "id": rid, "result": None})
        elif m == "exit":
            return
        elif rid is not None and m:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unbekannt"}})


if __name__ == "__main__":
    main()
