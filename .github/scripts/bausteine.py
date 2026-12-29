"""Wöchentliche Prüfung der festen Fassungen (kern/bausteine.json).

Läuft im Workflow „Bausteine“ (jeden Montag) und von Hand:

    python .github/scripts/bausteine.py            # nur suchen: schreibt bausteine-plan.json, ändert nichts
    python .github/scripts/bausteine.py --anwenden # Fassungen und Prüfsummen im Code aktualisieren
    python .github/scripts/bausteine.py --neu      # nur kern/bausteine.json aus dem Code neu schreiben

Regeln:
* Eine neue Fassung wird erst nach `warten` Tagen übernommen (siehe kern/bausteine.py, Standard 14).
* Bekannte Sicherheitslücken (OSV, https://api.osv.dev) heben die Wartezeit auf: dann sofort.
* Nur ganze Reihen werden verglichen: Steht im Code „3.14“ oder „20“, ist die Reihe gemeint und bleibt.
* Das Repository ist öffentlich. Ausgaben, Commit-Nachricht und Pull Request nennen nur Baustein und Fassung –
  niemals eine Lücke, eine Kennung (CVE, GHSA, OSV) oder den Grund der Eile.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WURZEL))
from kern import bausteine as B  # noqa: E402

PLAN = WURZEL / "bausteine-plan.json"
UA = {"User-Agent": "AI-Code-Assistant-Bausteine"}
OSV = "https://api.osv.dev/v1/query"
AUTO = {"pip", "npm", "nuget", "python", "docker", "action"}


# ------------------------------------------------------------------------------------------------ Netz
def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _get_json(url: str):
    return json.loads(_get(url).decode("utf-8", "replace"))


def _post_json(url: str, daten: dict):
    req = urllib.request.Request(url, data=json.dumps(daten).encode(), headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _datum(s: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _nrs(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


# ------------------------------------------------------------------------------------------------ Quellen
def _pypi(name: str) -> list[dict]:
    d = _get_json(f"https://pypi.org/pypi/{name}/json")
    out = []
    for ver, dateien in (d.get("releases") or {}).items():
        if not re.fullmatch(r"\d+(\.\d+)*", ver) or not dateien:
            continue
        out.append({"version": ver, "datum": _datum(dateien[0].get("upload_time_iso_8601") or "")})
    return sorted(out, key=lambda k: _nrs(k["version"]), reverse=True)


def _npm(name: str) -> list[dict]:
    d = _get_json(f"https://registry.npmjs.org/{name}")
    zeiten = d.get("time") or {}
    out = []
    for ver in d.get("versions") or {}:
        if re.fullmatch(r"\d+(\.\d+)*", ver):
            out.append({"version": ver, "datum": _datum(zeiten.get(ver, ""))})
    return sorted(out, key=lambda k: _nrs(k["version"]), reverse=True)


def _npm_integrity(name: str, version: str) -> str:
    d = _get_json(f"https://registry.npmjs.org/{name}/{version}")
    return str(((d.get("dist") or {}).get("integrity")) or "").removeprefix("sha512-")


def _nuget(name: str) -> list[dict]:
    d = _get_json(f"https://api.nuget.org/v3/registration5-semver1/{name}/index.json")
    out = []
    for seite in d.get("items") or []:
        eintraege = seite.get("items")
        if eintraege is None and seite.get("@id"):
            eintraege = (_get_json(seite["@id"]).get("items")) or []
        for it in eintraege or []:
            ce = it.get("catalogEntry") or {}
            ver = str(ce.get("version") or "")
            if re.fullmatch(r"\d+(\.\d+)*", ver):
                out.append({"version": ver, "datum": _datum(ce.get("published") or "")})
    return sorted(out, key=lambda k: _nrs(k["version"]), reverse=True)


def _github(repo: str) -> list[dict]:
    d = _get_json(f"https://api.github.com/repos/{repo}/releases/latest")
    ver = re.sub(r"^v", "", str(d.get("tag_name") or ""))
    return [{"version": ver, "datum": _datum(d.get("published_at") or "")}] if ver else []


def _python_org() -> list[dict]:
    t = _get("https://www.python.org/ftp/python/").decode("utf-8", "replace")
    out = []
    for ver, tag, mon, jahr in re.findall(r'href="(\d+\.\d+\.\d+)/"[^<]*</a>\s+(\d{1,2})-(\w{3})-(\d{4})', t):
        try:
            datum = datetime.datetime.strptime(f"{tag}-{mon}-{jahr}", "%d-%b-%Y").date()
        except ValueError:
            datum = None
        out.append({"version": ver, "datum": datum})
    return sorted(out, key=lambda k: _nrs(k["version"]), reverse=True)


def _node() -> list[dict]:
    d = _get_json("https://nodejs.org/dist/index.json")
    return sorted(({"version": str(x["version"]).lstrip("v"), "datum": _datum(x.get("date") or "")}
                   for x in d if x.get("lts")), key=lambda k: _nrs(k["version"]), reverse=True)


def _docker(name: str) -> list[dict]:
    d = _get_json(f"https://hub.docker.com/v2/repositories/{name}/tags?name=trixie&page_size=100")
    out = []
    for t in d.get("results") or []:
        m = re.fullmatch(r"(\d+\.\d+)-trixie", str(t.get("name") or ""))
        if m:
            out.append({"version": m.group(1), "datum": _datum(t.get("last_updated") or "")})
    return sorted(out, key=lambda k: _nrs(k["version"]), reverse=True)


def _action(repo: str) -> list[dict]:
    d = _get_json(f"https://api.github.com/repos/{repo}/releases/latest")
    tag = str(d.get("tag_name") or "")
    ver = tag.lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        return []
    ref = _get_json(f"https://api.github.com/repos/{repo}/git/ref/tags/{tag}")
    sha = str((ref.get("object") or {}).get("sha") or "")
    if (ref.get("object") or {}).get("type") == "tag":          # annotiertes Tag: auf den Commit zeigen
        sha = str((_get_json(str(ref["object"].get("url"))) .get("object") or {}).get("sha") or sha)
    return [{"version": ver, "datum": _datum(d.get("published_at") or ""), "sha": sha}] if sha else []


QUELLEN = {"pypi": lambda r: _pypi(r), "npm": lambda r: _npm(r), "nuget": lambda r: _nuget(r),
           "github": lambda r: _github(r), "python-org": lambda r: _python_org(),
           "nodejs": lambda r: _node(), "docker": lambda r: _docker(r), "github-action": lambda r: _action(r)}


def kandidat(eintrag: dict) -> dict | None:
    """Die neueste Fassung eines Bausteins, die nach der Wartezeit übernommen werden darf – oder None."""
    art, _, rest = str(eintrag.get("quelle", "")).partition(":")
    if art not in QUELLEN or not rest and art != "python-org":
        return None
    try:
        liste = QUELLEN[art](rest)
    except Exception:                                   # noqa: BLE001 – ein Netzfehler hält die anderen nicht auf
        return None
    alt = eintrag["version"]
    for k in liste:
        if not neuer(alt, k["version"], eintrag.get("art") == "python"):
            continue
        dringend = art in ("pypi", "npm", "nuget") and hat_schwere_luecke(art, eintrag["name"], alt)
        if B.darf_uebernehmen(k.get("datum"), dringend=dringend, warten=int(eintrag.get("warten", B.WARTEN))):
            return {**k, "dringend": dringend}
    return None


def neuer(alt: str, neu: str, gleiche_reihe: bool = False) -> bool:
    """Ist `neu` eine neuere Fassung? Reihen-Pins („3.14“, „20“) bleiben, wo sie sind."""
    if not neu or neu == alt or neu.startswith(alt + ".") or neu.startswith(alt + ".x"):
        return False
    if gleiche_reihe and _nrs(neu)[:2] != _nrs(alt)[:2]:
        return False
    if len(_nrs(alt)) < 3 or (alt.endswith(".x")):
        return False                                    # Reihe gemeint: bewusst nicht automatisch anheben
    return _nrs(neu) > _nrs(alt)


# ------------------------------------------------------------------------------------------------ Lücken
def hat_schwere_luecke(art: str, name: str, version: str) -> bool:
    """Meldet OSV eine bekannte Lücke mit hoher Schwere für genau diese Fassung? Kennungen bleiben hier."""
    ecosystem = {"pypi": "PyPI", "npm": "npm", "nuget": "NuGet"}.get(art)
    if not ecosystem:
        return False
    try:
        antwort = _post_json(OSV, {"package": {"ecosystem": ecosystem, "name": name}, "version": version})
    except Exception:                                   # noqa: BLE001
        return False
    return schwere_luecke(antwort)


def schwere_luecke(antwort: dict) -> bool:
    """Enthält die OSV-Antwort eine Lücke mit hoher oder kritischer Schwere?"""
    for v in antwort.get("vulns") or []:
        if not isinstance(v, dict):
            continue
        stufen = [str(s) for s in (v.get("database_specific") or {}).values() if isinstance(s, str)]
        stufen += [str(s.get("score")) for s in v.get("severity") or [] if isinstance(s, dict)]
        if any(s.upper() in ("CRITICAL", "HIGH") for s in stufen):
            return True
        for s in stufen:
            if s.startswith("CVSS:") and _cvss_hoch(s):
                return True
    return False


def _cvss_hoch(vektor: str) -> bool:
    """Grobe Einstufung: Angriff aus dem Netz, ohne Anmeldung, hohe Auswirkung auf Vertraulichkeit, Integrität
    oder Verfügbarkeit (CVSS 3.x Basiswert ab 7,0)."""
    if "/AV:N/" not in "/" + vektor + "/" and "AV:N" not in vektor:
        return False
    if "PR:N" not in vektor:
        return False
    return any(f"{k}:H" in vektor for k in ("C", "I", "A"))


# ------------------------------------------------------------------------------------------------ Plan
def plan(liste: list[dict], kandidaten=kandidat, heute: datetime.date | None = None) -> list[dict]:
    """Welche Bausteine bekommen eine neue Fassung? `heute` nur für Tests."""
    heute = heute or datetime.date.today()
    out = []
    for e in liste:
        if e.get("art") not in AUTO or str(e.get("quelle", "")).startswith("manuell"):
            continue
        k = kandidaten(e)
        if not k or not k.get("version"):
            continue
        if not B.darf_uebernehmen(k.get("datum"), heute, bool(k.get("dringend")),
                                  int(e.get("warten", B.WARTEN))):
            continue
        out.append({**e, "neu": k["version"], "sha": k.get("sha", "")})
    return out


def bericht(angewendet: list[dict]) -> str:
    """Text für Pull Request und Commit. Nennt nur Baustein und Fassung."""
    zeilen = ["Bausteine: Fassungen und Prüfsummen aktualisiert", "",
              "| Baustein | alt | neu |", "|---|---|---|"]
    zeilen += [f"| {u['name']} | {u['version']} | {u['neu']} |" for u in angewendet]
    zeilen += ["", "Dieser Pull Request wurde vom Workflow „Bausteine“ geöffnet und nicht zusammengeführt.",
               "Bitte die Tests abwarten und selbst entscheiden."]
    return "\n".join(zeilen) + "\n"


def kurz(angewendet: list[dict]) -> str:
    """Zeile für die Ausgabe des Workflows (ohne Kennungen, ohne Gründe)."""
    return f"{len(angewendet)} Bausteine aktualisiert"


# ------------------------------------------------------------------------------------------------ Anwenden
LOCK_ZEILE = re.compile(r"uv pip compile [^\n]*--exclude-newer \S+ [^\n]*")


def _ersetze(datei: Path, alt: str, neu: str, anzahl: int = 0) -> int:
    if not datei.exists():
        return 0
    t = datei.read_text(encoding="utf-8")
    if alt not in t:
        return 0
    n = t.count(alt) if not anzahl else min(anzahl, t.count(alt))
    datei.write_text(t.replace(alt, neu) if not anzahl else t.replace(alt, neu, anzahl),
                     encoding="utf-8", newline="\n")
    return n


def sperrlisten(root: Path, alte: list[str], tage: int = B.WARTEN) -> bool:
    """Die von uv erzeugten Sperrlisten neu schreiben (Aufruf steht im Kopf der Datei)."""
    datum = (datetime.date.today() - datetime.timedelta(days=tage)).isoformat()
    geaendert = False
    for name in alte or [p.name for p in (root / "installer").glob("*.lock")]:
        p = root / "installer" / name
        if not p.exists():
            continue
        kopf = "\n".join(p.read_text(encoding="utf-8").splitlines()[:4])
        m = LOCK_ZEILE.search(kopf)
        if not m:
            continue
        befehl = re.sub(r"--exclude-newer \S+", f"--exclude-newer {datum}", m.group(0))
        if not re.search(r"requirements\.txt|-r \S+\.in", befehl):
            befehl += " -o installer/" + name
        r = subprocess.run(befehl, shell=True, cwd=str(root), capture_output=True, text=True)
        geaendert = geaendert or (r.returncode == 0)
    return geaendert


def anwenden(root: Path, updates: list[dict]) -> list[dict]:
    """Fassungen und Prüfsummen im Code ersetzen. Liefert die wirklich übernommenen Änderungen."""
    fertig, locks = [], False
    for u in updates:
        datei = root / u["stelle"]
        try:
            if u["art"] == "pip" and u["stelle"].endswith(".lock"):
                locks = True
            elif u["name"].startswith("Python (eingebettet)"):
                v, alt = u["neu"], u["version"]
                daten = _get(f"https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip")
                summe = hashlib.sha256(daten).hexdigest()
                _ersetze(datei, f'$PyVersion = "{alt}"', f'$PyVersion = "{v}"')
                t = datei.read_text(encoding="utf-8")
                t = re.sub(r'(\$PySha\s*= ")[0-9a-f]{64}(")', rf"\g<1>{summe}\g<2>", t, count=1)
                datei.write_text(t, encoding="utf-8", newline="\n")
            elif u["art"] == "pip" and u["name"].lower() in ("pywebview", "sqlglot"):
                meta = _get_json(f"https://pypi.org/pypi/{u['name']}/{u['neu']}/json")
                rad = next((x for x in meta.get("urls") or [] if str(x.get("filename", "")).endswith("-py3-none-any.whl")), None)
                if not rad:
                    continue
                _ersetze(datei, f'"{u["name"]}": ("{u["version"]}"', f'"{u["name"]}": ("{u["neu"]}"')
                t = datei.read_text(encoding="utf-8")
                t = re.sub(rf'("{re.escape(u["name"])}": \("{re.escape(u["neu"])}", ")[0-9a-f]{{64}}(")',
                           rf'\g<1>{rad["digests"]["sha256"]}\g<2>', t, count=1)
                datei.write_text(t, encoding="utf-8", newline="\n")
            elif u["art"] == "npm" and datei.name == "ui5.py":
                intg = _npm_integrity(u["name"], u["neu"])
                if not intg:
                    continue
                _ersetze(datei, f'VERSION = "{u["version"]}"', f'VERSION = "{u["neu"]}"')
                t = datei.read_text(encoding="utf-8")
                t = re.sub(r'(SHA512 = ")[^"]+(")', rf"\g<1>{intg}\g<2>", t, count=1)
                datei.write_text(t, encoding="utf-8", newline="\n")
            elif u["art"] == "npm" and datei.name in ("abapunit.py", "lauf.py"):
                _ersetze(datei, f'"{u["version"]}"', f'"{u["neu"]}"')
                _ersetze(datei, f'VERSION = "{u["version"]}"', f'VERSION = "{u["neu"]}"')
                _ersetze(datei, f'@{u["version"]}"', f'@{u["neu"]}"')
            elif u["art"] == "npm":
                if not _ersetze(datei, f'{u["name"]}@{u["version"]}', f'{u["name"]}@{u["neu"]}'):
                    continue
            elif u["art"] == "nuget":
                if not _ersetze(datei, f'CSHARP_LS = "{u["version"]}"', f'CSHARP_LS = "{u["neu"]}"'):
                    continue
            elif u["art"] == "docker":
                if not _ersetze(datei, f'python:{u["version"]}-trixie', f'python:{u["neu"]}-trixie'):
                    continue
            elif u["art"] == "pip":
                if not _ersetze(datei, f'pytest=={u["version"]}', f'pytest=={u["neu"]}'):
                    continue
            elif u["art"] == "action":
                sha = u.get("sha") or ""
                if not sha:
                    continue
                t = datei.read_text(encoding="utf-8")
                neu = re.sub(rf"(uses:\s*{re.escape(u['name'])}@)[0-9a-f]{{40}}(\s*#\s*)\S+",
                             rf"\g<1>{sha}\g<2>v{u['neu']}", t)
                if neu == t:
                    continue
                datei.write_text(neu, encoding="utf-8", newline="\n")
            else:
                continue
        except Exception:                               # noqa: BLE001 – ein Baustein hält die anderen nicht auf
            continue
        fertig.append(u)
    if locks:
        sperrlisten(root, sorted({u["stelle"].split("/", 1)[1] for u in updates if u["stelle"].endswith(".lock")}))
    liste = B.sammeln(root)
    json_schreiben(root, liste)
    return fertig


def json_schreiben(root: Path, liste: list[dict]) -> None:
    (root / "kern" / "bausteine.json").write_text(
        json.dumps({"stand": datetime.date.today().isoformat(), "bausteine": liste}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    root = WURZEL
    if "--neu" in argv:
        json_schreiben(root, B.sammeln(root))
        print("kern/bausteine.json neu geschrieben")
        return 0
    if "--anwenden" in argv:
        updates = json.loads(PLAN.read_text(encoding="utf-8")) if PLAN.exists() else []
        fertig = anwenden(root, updates)
        if not fertig:
            print("Keine Änderung")
            return 0
        text = bericht(fertig)
        (root / "bausteine-pr.md").write_text(text, encoding="utf-8", newline="\n")
        print(kurz(fertig))
        return 0
    updates = plan(B.laden())
    if not updates:
        PLAN.unlink(missing_ok=True)
        print("Keine neuen Fassungen")
        return 0
    PLAN.write_text(json.dumps(updates, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(kurz(updates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
