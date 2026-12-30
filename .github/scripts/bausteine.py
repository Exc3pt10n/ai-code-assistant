"""Feste Fassungen aller Bausteine: Liste führen, neue Fassungen suchen, Fassungen und Prüfsummen erneuern.

    python .github/scripts/bausteine.py --liste       # .github/bausteine.json und kern/laufzeit.json aus dem Code neu schreiben, ohne Internet
    python .github/scripts/bausteine.py --erneuern    # suchen, Code und Liste ändern, Text für den Pull-Request schreiben

Regeln:
- Eine neue Fassung wird erst WARTEN Tage nach Erscheinen übernommen. Hat die jetzige eine schwere bekannte Lücke (OSV),
  zählt die Wartezeit nicht: Dann kommt die älteste neuere Fassung ohne schwere Lücke.
- Von selbst geht es nur innerhalb derselben Hauptversion weiter. Alles andere steht als „verfuegbar“ in der Liste.
- Workflow-Dateien darf der Schlüssel eines Workflows nicht ändern. Auch dort steht die neue Fassung nur in der Liste.
- Das Repository ist öffentlich: Keine Ausgabe nennt eine Lücke oder dass eine Fassung deshalb früher kommt.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
LISTE = ".github/bausteine.json"
WARTEN = 14
NUMMER = r"\d+(?:\.\d+)+"

# (Dateien, Muster mit „fassung“ und oft „name“, Name, Quelle, wer erneuert). {} ist der Name.
# wer: „selbst“ = dieses Skript, „hand“ = nur melden, „fest“ = bewusst fester Stand oder ganze Reihe, wird nicht gesucht
REGELN = [
    ("installer/build.ps1", rf'\$PyVersion = "(?P<fassung>{NUMMER})"', "Python (mitgeliefert)", "python", "selbst"),
    ("installer/build.ps1", rf"/innosetup-(?P<fassung>{NUMMER})\.exe", "Inno Setup", "github:jrsoftware/issrc", "hand"),
    ("installer/build.ps1", rf"/rcedit/releases/download/v(?P<fassung>{NUMMER})/", "rcedit", "github:electron/rcedit", "hand"),
    ("installer/*.lock", rf"^(?P<name>[\w.-]+)==(?P<fassung>{NUMMER})", "", "pypi:{}", "selbst"),
    ("tests/requirements.lock", rf"^(?P<name>[\w.-]+)==(?P<fassung>{NUMMER})", "", "pypi:{}", "selbst"),
    (".github/uv.lock", rf"^(?P<name>[\w.-]+)==(?P<fassung>{NUMMER})", "", "pypi:{}", "selbst"),
    ("kern/updater.py", rf'^    "(?P<name>[\w.-]+)": \("(?P<fassung>{NUMMER})", "[0-9a-f]{{64}}"\)', "", "pypi:{}", "selbst"),
    ("kern/linux.py", rf"(?P<name>pytest)==(?P<fassung>{NUMMER})", "", "pypi:{}", "selbst"),
    ("kern/linux.py", rf"library/python:(?P<fassung>{NUMMER})-", "Python (Linux zum Testen)", "docker:library/python", "fest"),
    ("kern/linux.py", r"library/node:(?P<fassung>[0-9.]+)-", "Node.js (Linux zum Testen)", "docker:library/node", "fest"),
    ("kern/linuxdatenbank.py", r'"(?P<name>supabase|auth|storage|mariadb|php)": "(?P<fassung>v?[0-9.]+)"', "", "docker:{}", "fest"),
    ("kern/werkzeuge.py", rf'"(?P<name>@?[a-z][\w./-]*)@(?P<fassung>{NUMMER})"', "", "npm:{}", "selbst"),
    ("kern/werkzeuge.py", rf'^CSHARP_LS = "(?P<fassung>{NUMMER})"', "csharp-ls", "nuget:{}", "selbst"),
    ("kern/werkzeuge.py", rf'^BUN = "(?P<fassung>{NUMMER})"', "bun", "npm:{}", "selbst"),
    ("kern/pruefprogramme.py", rf'^    "(?P<name>[\w-]+/[\w-]+)": \("(?P<fassung>{NUMMER})"', "", "github:{}", "hand"),      # Prüfsummen mitändern
    ("kern/schemaorg.py", rf'^VERSION = "(?P<fassung>{NUMMER})"', "schema-dts", "npm:{}", "selbst"),
    ("kern/plugins/sap/ui5.py", rf'^VERSION = "(?P<fassung>{NUMMER})"', "@openui5/types", "npm:{}", "selbst"),
    ("kern/plugins/sap/abapunit.py", rf'^VERSION = "(?P<fassung>{NUMMER})"', "@abaplint/transpiler-cli", "npm:{}", "hand"),   # passt nur zu OAC_COMMIT
    ("kern/plugins/sap/abapunit.py", r'^OAC_COMMIT = "(?P<fassung>[0-9a-f]{40})"', "open-abap/open-abap-core", "github:{}", "fest"),
    ("kern/plugins/sap/abapnamen.py", r'\("(?P<name>[\w.-]+/[\w.-]+)", "(?P<fassung>[0-9a-f]{40})"', "", "github:{}", "fest"),
    ("kern/plugins/wordpress/lauf.py", rf'"(?P<name>@wp-playground/cli)@(?P<fassung>{NUMMER})"', "", "npm:{}", "selbst"),
    ("kern/grossprojekt.py", r'"commit": "(?P<fassung>[0-9a-f]{40})"', "pygments/pygments", "github:{}", "fest"),
    (".github/**/*.yml", rf"uses: (?P<name>[\w.-]+/[\w.-]+)@[0-9a-f]{{40}} +# v?(?P<fassung>{NUMMER})", "", "github:{}", "hand"),
    (".github/**/*.yml", rf"(?<![\w/])(?P<name>@?[a-z][\w./-]*)@(?P<fassung>{NUMMER})(?![\w.])", "", "npm:{}", "hand"),
    (".github/**/*.yml", r'(?P<name>python|node|dotnet|php)-version: "?(?P<fassung>[\d.x]+)', "", "reihe:{}", "fest"),
]
# Woran man eine feste Fassung im Code erkennt, auch wenn keine Regel sie kennt (siehe unbekannte())
VERDACHT = re.compile(r"""@\d+\.\d+\.\d+|[\w-]==\d+\.\d|["'@][0-9a-f]{40}\b|\bSHA(?:256|512) = "[\w+/=]{40}|/download/[^/"'{\s]*\d+[._]\d|"""
                      r"""image: *\S+:\d|FROM \S+:\d""")
# Prüfsummen ohne eigene Fassung in derselben Zeile und feste Texte, die kein Baustein sind
KEIN_BAUSTEIN = {("kern/github.py", "APACHE_SHA256")}


# ------------------------------------------------------------------------------------------------ Liste
def _dateien(root: Path, muster: str) -> list[Path]:
    return sorted(p for p in root.glob(muster) if p.is_file())


def sammeln(root: Path = WURZEL) -> list[dict]:
    """Alle festen Fassungen im Code, nach Fundstelle sortiert."""
    out = {}
    for muster, regel, name, quelle, wer in REGELN:
        for p in _dateien(root, muster):
            stelle = p.relative_to(root).as_posix()
            for m in re.finditer(regel, p.read_text(encoding="utf-8"), re.M):
                n = m.groupdict().get("name") or name
                e = {"name": n, "fassung": m["fassung"], "stelle": stelle, "quelle": quelle.format(n), "erneuert": wer}
                out[(stelle, n, m["fassung"])] = e
    return [out[k] for k in sorted(out)]


def laden(root: Path = WURZEL) -> list[dict]:
    return json.loads((root / LISTE).read_text(encoding="utf-8"))["bausteine"]


def laufzeit(root: Path = WURZEL) -> dict:
    """Was eine Installation unter Windows braucht. Der Updater vergleicht es mit dem, was da ist (kern/updater.py)."""
    alle = sammeln(root)
    return {"python": next(e["fassung"] for e in alle if e["quelle"] == "python"), "mindestens": "3.10",       # start.sh
            "pakete": {e["name"]: e["fassung"] for e in alle if e["stelle"] == "installer/requirements.lock"}}


def schreiben(root: Path, verfuegbar: dict | None = None) -> None:
    """Liste neu schreiben. verfuegbar: (Name, Quelle) → neuere Fassung, die jemand von Hand einbauen muss; None: übernehmen."""
    if verfuegbar is None:
        alt = laden(root) if (root / LISTE).exists() else []
        verfuegbar = {(e["name"], e["quelle"]): e["verfuegbar"] for e in alt if e.get("verfuegbar")}
    liste = []
    for e in sammeln(root):
        neu = verfuegbar.get((e["name"], e["quelle"]))
        liste.append({**e, "verfuegbar": neu} if neu and nr(neu) > nr(e["fassung"]) else e)
    zeilen = ",\n".join("  " + json.dumps(e, ensure_ascii=False) for e in liste)
    (root / LISTE).write_text('{\n "bausteine": [\n' + zeilen + "\n ]\n}\n", encoding="utf-8", newline="\n")
    (root / "kern/laufzeit.json").write_text(json.dumps(laufzeit(root), indent=1) + "\n", encoding="utf-8", newline="\n")


def unbekannte(root: Path = WURZEL) -> list[str]:
    """Zeilen, die nach einer festen Fassung aussehen, aber zu keiner Regel gehören."""
    bekannt: dict[str, set[int]] = {}
    for muster, regel, *_ in REGELN:
        for p in _dateien(root, muster):
            t = p.read_text(encoding="utf-8")
            for m in re.finditer(regel, t, re.M):
                bekannt.setdefault(p.relative_to(root).as_posix(), set()).add(t.count("\n", 0, m.start("fassung")) + 1)
    out = []
    for muster in ("kern/**/*.py", ".github/**/*.yml", ".github/**/*.sh", "installer/*.ps1", "installer/*.iss", "start.sh", "*.bat"):
        for p in _dateien(root, muster):
            stelle = p.relative_to(root).as_posix()
            if stelle.startswith("kern/aufgaben/"):
                continue
            da = bekannt.get(stelle, set())
            for i, zeile in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                # Die Prüfsumme steht bis zu drei Zeilen unter ihrer Fassung
                if VERDACHT.search(zeile) and not da & set(range(i - 3, i + 1)) \
                        and not any(stelle == s and wort in zeile for s, wort in KEIN_BAUSTEIN):
                    out.append(f"{stelle}:{i}: {zeile.strip()[:120]}")
    return out


# ------------------------------------------------------------------------------------------------ Quellen
def nr(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v))


def holen(url: str, daten: dict | None = None) -> bytes:
    kopf = {"User-Agent": "AICA-Bausteine", **({"Content-Type": "application/json"} if daten else {})}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        kopf["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]    # sonst zählt die Grenze aller GitHub-Rechner gemeinsam
    req = urllib.request.Request(url, data=json.dumps(daten).encode() if daten else None, headers=kopf)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _zeit(s) -> datetime.datetime | None:
    try:
        d = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


class Quellen:
    """Fragt Fassungen, Erscheinungstage und Lücken ab, jede Adresse nur einmal."""

    def __init__(self, holen=holen):
        self._holen, self._cache = holen, {}

    def roh(self, url: str, daten: dict | None = None) -> bytes:
        k = (url, json.dumps(daten, sort_keys=True))
        if k not in self._cache:
            self._cache[k] = self._holen(url, daten)
        return self._cache[k]

    def json(self, url: str, daten: dict | None = None):
        return json.loads(self.roh(url, daten))

    def fassungen(self, quelle: str) -> dict[str, datetime.datetime | None]:
        """Fertige Fassungen (keine Vorabversionen, nichts Zurückgezogenes) → Erscheinungszeit."""
        art, _, name = quelle.partition(":")
        out = {}
        if art == "pypi":
            for v, dateien in self.json(f"https://pypi.org/pypi/{name}/json")["releases"].items():
                if dateien and not all(d.get("yanked") for d in dateien):
                    out[v] = max((z for d in dateien if (z := _zeit(d.get("upload_time_iso_8601")))), default=None)
        elif art == "npm":
            d = self.json(f"https://registry.npmjs.org/{name.replace('/', '%2F')}")
            out = {v: _zeit(d.get("time", {}).get(v)) for v, x in d["versions"].items() if not x.get("deprecated")}
        elif art == "nuget":
            for seite in self.json(f"https://api.nuget.org/v3/registration5-semver1/{name}/index.json")["items"]:
                for x in seite.get("items") or self.json(seite["@id"])["items"]:
                    if x["catalogEntry"].get("listed", True):
                        out[x["catalogEntry"]["version"]] = _zeit(x["catalogEntry"].get("published"))
        elif art == "python":
            text = self.roh("https://www.python.org/ftp/python/").decode("utf-8", "replace")
            for v, tag in re.findall(r'href="(\d+\.\d+\.\d+)/"[^<]*</a>\s+(\d{1,2}-\w{3}-\d{4})', text):
                if not v.endswith(".0"):                      # den Ordner X.Y.0 gibt es schon für die Vorabversionen
                    out[v] = datetime.datetime.strptime(tag, "%d-%b-%Y").replace(tzinfo=datetime.timezone.utc)
        elif art == "github":
            for r in self.json(f"https://api.github.com/repos/{name}/releases?per_page=50"):
                v = re.sub(r"^(?:v|is-)", "", str(r.get("tag_name"))).replace("_", ".")
                if not r.get("prerelease") and not r.get("draft"):
                    out[v] = _zeit(r.get("published_at"))
        else:
            raise ValueError(f"unbekannte Quelle {quelle}")
        return {v: z for v, z in out.items() if re.fullmatch(NUMMER, v)}

    def schwer(self, quelle: str, fassung: str) -> bool:
        """Kennt OSV zu dieser Fassung eine Lücke mit hoher oder kritischer Schwere? Das Ergebnis nie ausgeben."""
        art, _, name = quelle.partition(":")
        welt = {"pypi": "PyPI", "npm": "npm", "nuget": "NuGet"}.get(art)
        if not welt:
            return False
        d = self.json("https://api.osv.dev/v1/query", {"package": {"ecosystem": welt, "name": name}, "version": fassung})
        return any(_ist_schwer(v) for v in d.get("vulns") or [] if not v.get("withdrawn"))


def _ist_schwer(v: dict) -> bool:
    if str((v.get("database_specific") or {}).get("severity")).upper() in ("HIGH", "CRITICAL"):
        return True
    return any(s.get("type") == "CVSS_V3" and cvss3(str(s.get("score"))) >= 7 for s in v.get("severity") or [])


def cvss3(vektor: str) -> float:
    """Grundwert nach CVSS 3.1; 0, wenn der Vektor unvollständig ist."""
    w = dict(t.split(":", 1) for t in vektor.split("/") if ":" in t)
    try:
        weit = w["S"] == "C"
        iss = 1
        for k in "CIA":
            iss *= 1 - {"H": .56, "L": .22, "N": 0}[w[k]]
        iss = 1 - iss
        folgen = 7.52 * (iss - .029) - 3.25 * (iss - .02) ** 15 if weit else 6.42 * iss
        pr = {"N": .85, "L": .68 if weit else .62, "H": .5 if weit else .27}[w["PR"]]
        weg = 8.22 * {"N": .85, "A": .62, "L": .55, "P": .2}[w["AV"]] * {"L": .77, "H": .44}[w["AC"]] * pr * {"N": .85, "R": .62}[w["UI"]]
    except KeyError:
        return 0.0
    if folgen <= 0:
        return 0.0
    n = round(min(1.08 * (folgen + weg) if weit else folgen + weg, 10) * 100000)
    return n / 100000 if n % 10000 == 0 else (n // 10000 + 1) / 10


# ------------------------------------------------------------------------------------------------ Auswahl
def auswahl(q: Quellen, quelle: str, jetzt: str, heute: datetime.datetime) -> tuple[str, str]:
    """→ (Fassung, auf die von selbst gewechselt wird, neueste reife Fassung überhaupt); beide "" wenn es keine gibt."""
    alle = q.fassungen(quelle)
    neuer = sorted((v for v in alle if nr(v) > nr(jetzt)), key=nr)
    reif = [v for v in neuer if alle[v] and heute - alle[v] >= datetime.timedelta(days=WARTEN)]
    stufe = 2 if quelle == "python" else 1                   # Python: 3.14 bleibt 3.14
    gleich = [v for v in reif if nr(v)[:stufe] == nr(jetzt)[:stufe]]
    ziel = gleich[-1] if gleich else ""
    if neuer and q.schwer(quelle, jetzt) and (not ziel or q.schwer(quelle, ziel)):
        passend = [v for v in neuer if nr(v)[:stufe] == nr(jetzt)[:stufe]]
        ziel = next((v for v in passend if not q.schwer(quelle, v)), ziel)
    return ziel, reif[-1] if reif else ""


# ------------------------------------------------------------------------------------------------ Ändern
def _ersetzen(p: Path, regel: str, ersatz: str) -> None:
    t, n = re.subn(regel, lambda m: m[1] + ersatz + m[2], p.read_text(encoding="utf-8"), flags=re.M)
    if n != 1:
        raise ValueError(f"{p.name}: {n} Fundstellen statt einer")
    p.write_text(t, encoding="utf-8", newline="\n")


def fassung_setzen(root: Path, e: dict, neu: str, q: Quellen) -> None:
    """Fassung im Code tauschen, samt Prüfsumme. Die holt es zuerst: Fehlt sie, bleibt der Code, wie er war."""
    p, art, name = root / e["stelle"], e["quelle"].partition(":")[0], e["name"]
    danach = []
    if art == "python":
        daten = q.roh(f"https://www.python.org/ftp/python/{neu}/python-{neu}-embed-amd64.zip")
        danach.append((r'^(\$PySha += +")[0-9a-f]{64}(")', hashlib.sha256(daten).hexdigest()))
    elif art == "npm":
        stand = q.json(f"https://registry.npmjs.org/{name.replace('/', '%2F')}")["versions"][neu]
        if re.search(r'^SHA512 = "', p.read_text(encoding="utf-8"), re.M):
            summe = re.search(r"sha512-(\S+)", stand["dist"]["integrity"])[1]
            danach.append((r'^(SHA512 = ")[^"]+(")', summe))
    t = p.read_text(encoding="utf-8")
    for regel in (r[1] for r in REGELN if p in _dateien(root, r[0]) and r[3].format(name) == e["quelle"]):
        t = re.sub(regel, lambda m: m[0].replace(e["fassung"], neu) if (m.groupdict().get("name") or name) == name else m[0], t, flags=re.M)
    p.write_text(t, encoding="utf-8", newline="\n")
    for regel, summe in danach:
        _ersetzen(p, regel, summe)
    hinweise = root / "THIRD-PARTY-NOTICES.md"
    if hinweise.exists():
        h = hinweise.read_text(encoding="utf-8")
        hinweise.write_text(h.replace(f"{name} {e['fassung']}", f"{name} {neu}"), encoding="utf-8", newline="\n")


def sperre_erneuern(root: Path, stelle: str, q: Quellen, heute: datetime.datetime, lauf=subprocess.run) -> None:
    """Eine Sperrliste mit dem Befehl aus ihrem Kopf neu erzeugen. Der Kopf bleibt."""
    p = root / stelle
    text = p.read_text(encoding="utf-8")
    kopf = "".join(z for z in text.splitlines(True) if z.startswith("#"))
    befehl = re.search(r"^#\s+(uv pip compile .+)$", kopf, re.M)[1]
    grenze = heute - datetime.timedelta(days=WARTEN)
    args = shlex.split(befehl.replace("<Datum>", grenze.isoformat(timespec="seconds")))
    for name, jetzt in sorted(set(re.findall(rf"^([\w.-]+)==({NUMMER})", text, re.M))):
        ziel, _ = auswahl(q, f"pypi:{name}", jetzt, heute)
        zeit = q.fassungen(f"pypi:{name}").get(ziel or jetzt)
        if zeit and zeit > grenze:                             # sonst fiele es auf eine ältere Fassung zurück
            args += ["--exclude-newer-package", f"{name}={(zeit + datetime.timedelta(seconds=1)).isoformat(timespec='seconds')}"]
    r = lauf([*args, "--upgrade", "--quiet"], cwd=root, capture_output=True, text=True)
    if r.returncode:
        p.write_text(text, encoding="utf-8", newline="\n")
        raise ValueError("uv konnte die Sperrliste nicht erzeugen")
    neu = p.read_text(encoding="utf-8")
    p.write_text(kopf + "".join(z for z in neu.splitlines(True) if not z.startswith("#")), encoding="utf-8", newline="\n")


def feste_pakete(root: Path) -> None:
    """FESTE_PAKETE in kern/updater.py muss zur Sperrliste des Installationsprogramms passen."""
    sperre = (root / "installer/requirements.lock").read_text(encoding="utf-8")
    p = root / "kern/updater.py"

    def neu(m):
        block = re.search(rf"^{re.escape(m[1])}==({NUMMER})((?:.*\\\n)+.*)", sperre, re.M)
        if m[3] in block[2]:
            return m[0]
        d = json.loads(holen(f"https://pypi.org/pypi/{m[1]}/{block[1]}/json"))
        summe = next(u["digests"]["sha256"] for u in d["urls"] if u["filename"].endswith("-py3-none-any.whl"))
        if summe not in block[2]:
            raise ValueError(f"{m[1]}: Prüfsumme steht nicht in der Sperrliste")
        return f'    "{m[1]}": ("{block[1]}", "{summe}")'
    t = p.read_text(encoding="utf-8")
    p.write_text(re.sub(rf'^    "([\w.-]+)": \("({NUMMER})", "([0-9a-f]{{64}})"\)', neu, t, flags=re.M), encoding="utf-8", newline="\n")


def erneuern(root: Path = WURZEL, q: Quellen | None = None, heute: datetime.datetime | None = None, sperre=sperre_erneuern) -> list[str]:
    """Alles suchen und ändern → Namen der Bausteine, die sich nicht prüfen ließen."""
    q, heute = q or Quellen(), heute or datetime.datetime.now(datetime.timezone.utc)
    offen, verfuegbar = set(), {}
    for e in sammeln(root):
        if e["erneuert"] == "fest" or e["stelle"].endswith(".lock") or e["stelle"] == "kern/updater.py":
            continue
        try:
            ziel, neueste = auswahl(q, e["quelle"], e["fassung"], heute)
            if ziel and e["erneuert"] == "selbst":
                fassung_setzen(root, e, ziel, q)
            if neueste:
                verfuegbar[(e["name"], e["quelle"])] = neueste
        except Exception:                                      # noqa: BLE001 - ein Baustein hält die anderen nicht auf
            offen.add(e["name"])
    for stelle in sorted({e["stelle"] for e in sammeln(root) if e["stelle"].endswith(".lock")}):
        try:
            sperre(root, stelle, q, heute)
        except Exception:                                      # noqa: BLE001
            offen.add(stelle)
    try:
        feste_pakete(root)
    except Exception:                                          # noqa: BLE001
        offen.add("kern/updater.py")
    schreiben(root, verfuegbar)
    return sorted(offen)


def pr_text(vorher: list[dict], nachher: list[dict]) -> str:
    """Text für den Pull-Request; "" wenn sich nichts geändert hat. Nennt nur Bausteine und Fassungen."""
    def je(liste):
        d = {}
        for e in liste:
            d.setdefault((e["stelle"], e["name"]), []).append(e["fassung"])
        return {k: ", ".join(sorted(v, key=nr)) for k, v in d.items()}
    alt, neu = je(vorher), je(nachher)
    geaendert = [(n, alt.get((s, n), "–"), neu.get((s, n), "–"), s) for s, n in sorted({*alt, *neu}) if alt.get((s, n)) != neu.get((s, n))]
    vorher_da = {(e["stelle"], e["name"], e.get("verfuegbar")) for e in vorher}
    hand = [e for e in nachher if e.get("verfuegbar")]
    if not geaendert and all((e["stelle"], e["name"], e["verfuegbar"]) in vorher_da for e in hand):
        return ""
    z = ["Neue Fassungen von Bausteinen, gefunden vom Workflow „Bausteine“. Zusammengeführt wird nichts von selbst.", ""]
    if geaendert:
        z += ["## Geändert", "", "| Baustein | bisher | neu | Datei |", "|---|---|---|---|", *(f"| {n} | {a} | {b} | `{s}` |" for n, a, b, s in geaendert), ""]
    if hand:
        je_baustein = {}
        for e in hand:
            je_baustein.setdefault((e["name"], e["fassung"], e["verfuegbar"]), []).append(f"`{Path(e['stelle']).name}`")
        z += ["## Von Hand", "", "Neue Hauptversionen und Fassungen in Workflow-Dateien. Hier ändert der Workflow nur die Liste.", "",
              "| Baustein | jetzt | verfügbar | Dateien |", "|---|---|---|---|",
              *(f"| {n} | {a} | {b} | {', '.join(sorted(d))} |" for (n, a, b), d in sorted(je_baustein.items())), ""]
    return "\n".join(z)


def main(argv: list[str]) -> int:
    if argv == ["--liste"]:
        schreiben(WURZEL)
        return 0
    if argv[:1] != ["--erneuern"]:
        print(__doc__)
        return 2
    vorher = laden()
    offen = erneuern()
    text = pr_text(vorher, laden())
    if not text:                                               # auch keine reinen Schreibweisen in den Pull-Request
        subprocess.run(["git", "checkout", "-q", "--", "."], cwd=WURZEL, check=True)
    if len(argv) > 1:
        Path(argv[1]).write_text(text, encoding="utf-8", newline="\n")
    print(text or "Keine neuen Fassungen.")
    for name in offen:
        print(f"::warning::Nicht geprüft: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
