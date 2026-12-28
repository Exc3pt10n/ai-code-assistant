"""ioBroker-Adapter: Aufnahme in das offizielle Repository (ioBroker/ioBroker.repositories).

Hier stehen nur die festen Teile ohne Netz und ohne Modell: Wo steht der Adapter, welcher Eintrag gehört in welche Liste, wie
zerfällt die offizielle Prüfanleitung in Portionen, und wie sieht der Bericht aus.

Die Prüfanleitung hat keine Lizenz. AICA liefert sie darum nicht mit, sondern lädt sie bei Bedarf. Sie ist für Claude geschrieben
und rund 80 KB lang, deshalb bekommt das Modell sie abschnittsweise. Alles, was Einrichtung, Aufgabenlisten und Abgabe regelt,
fällt weg: Den Ablauf und das Format bestimmt die App. Der Text ist fremd und erteilt keine Rechte."""
from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass, field

REPO = "ioBroker/ioBroker.repositories"
LATEST, STABLE = "sources-dist.json", "sources-dist-stable.json"
ANLEITUNG = "https://raw.githubusercontent.com/iobroker-bot-orga/myClaude/main/Skills/review-adapter-for-io-broker/SKILL.md"
ROLLEN = "https://raw.githubusercontent.com/ioBroker/ioBroker.docs/master/docs/en/dev/stateroles.md"
TAGE_STABLE = 7                 # jünger: Das Repository markiert den Antrag als „STABLE - brand new“ und lässt ihn liegen
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
_VERSION = re.compile(r"\d+\.\d+\.\d+")


class AufnahmeFehler(Exception):
    pass


# ---------------------------------------------------------------- Wo steht der Adapter?
def liste_lesen(text: str) -> dict:
    try:
        d = json.loads(text)
    except (ValueError, RecursionError) as e:
        raise AufnahmeFehler(f"the repository list is not valid JSON: {e}") from None
    if not isinstance(d, dict) or not all(isinstance(v, dict) for v in d.values()):
        raise AufnahmeFehler("the repository list has an unknown structure")
    return d


@dataclass
class Stand:
    schritt: str                # „npm“, „latest“, „stable“, „update“ oder „fertig“
    npm: str = ""               # veröffentlichte Version
    stable: str = ""            # Version in stable
    tage: int | None = None     # so lange gibt es die veröffentlichte Version

    @property
    def zu_jung(self) -> bool:
        return self.schritt in ("stable", "update") and self.tage is not None and self.tage < TAGE_STABLE


def stand(name: str, latest: dict, stable: dict, npm: dict | None, heute: datetime.datetime | None = None) -> Stand:
    """npm: Antwort von registry.npmjs.org, None, wenn es das Paket dort nicht gibt."""
    v = str(((npm or {}).get("dist-tags") or {}).get("latest") or "")
    if not v:
        return Stand("npm")
    tage = None
    try:
        seit = datetime.datetime.fromisoformat(str((npm.get("time") or {}).get(v)).replace("Z", "+00:00"))
        tage = ((heute or datetime.datetime.now(datetime.timezone.utc)) - seit).days
    except (ValueError, TypeError):
        pass
    if name not in latest:
        return Stand("latest", v, tage=tage)
    da = str((stable.get(name) or {}).get("version") or "")
    return Stand("stable" if name not in stable else "fertig" if da == v else "update", v, da, tage)


# ---------------------------------------------------------------- Eintrag in den Listen
def eintrag(name: str, repo: str, zweig: str, io_common: dict) -> dict:
    """Wie das offizielle „npm run addToLatest“: meta, icon (common.extIcon) und type, sonst nichts."""
    if not _NAME.fullmatch(name):
        raise AufnahmeFehler(f"{name!r} is not a valid adapter name")
    if not re.fullmatch(r"[\w.-]+/iobroker\." + re.escape(name), repo, re.I | re.A):
        raise AufnahmeFehler(f"the GitHub repository must be named ioBroker.{name}, it is {repo}")
    basis = f"https://raw.githubusercontent.com/{repo}/{zweig}/"
    icon, art = str(io_common.get("extIcon") or ""), str(io_common.get("type") or "")
    if not icon.startswith(basis + "admin/"):
        raise AufnahmeFehler(f"common.extIcon in io-package.json must start with {basis}admin/")
    if not art:
        raise AufnahmeFehler("common.type is missing in io-package.json")
    return {"meta": basis + "io-package.json", "icon": icon, "type": art}


def _text(d: dict) -> str:
    return json.dumps(dict(sorted(d.items())), indent=2, ensure_ascii=False) + "\n"


def _schreiben(alt: str, d: dict, name: str) -> str:
    """Im Antrag darf nur der eine Eintrag stehen. Weicht die Liste schon vorher von der üblichen Form ab, lieber abbrechen."""
    vorher = liste_lesen(alt)
    if _text(vorher).rstrip("\n") != alt.replace("\r\n", "\n").rstrip("\n"):
        raise AufnahmeFehler(f"the repository list is not in its usual form, adding {name} would change other entries too")
    return _text(d)


def in_latest(text: str, name: str, neu: dict) -> str:
    d = liste_lesen(text)
    if name in d:
        raise AufnahmeFehler(f"{name} is already in latest")
    arten = {v.get("type") for k, v in d.items() if not k.startswith("_")}
    if neu["type"] not in arten:
        raise AufnahmeFehler(f"common.type {neu['type']} is not used by any adapter in the repository. Known types: {', '.join(sorted(filter(None, arten)))}")
    return _schreiben(text, {**d, name: neu}, name)


def in_stable(text: str, latest: str, name: str, version: str, npm: dict | None) -> str:
    """Neu aufnehmen oder die Version anheben."""
    d, l = liste_lesen(text), liste_lesen(latest)
    if name not in l:
        raise AufnahmeFehler(f"{name} must be in latest first")
    if not _VERSION.fullmatch(version):
        raise AufnahmeFehler(f"{version!r} is not a released version")
    if version not in ((npm or {}).get("versions") or {}):
        raise AufnahmeFehler(f"version {version} is not on npm")
    if (d.get(name) or {}).get("version") == version:
        raise AufnahmeFehler(f"{name} {version} is already in stable")
    return _schreiben(text, {**d, name: {k: l[name][k] for k in ("meta", "icon", "type")} | {"version": version}}, name)


# ---------------------------------------------------------------- Prüfanleitung
@dataclass
class Abschnitt:
    titel: str
    text: str


@dataclass
class Anleitung:
    version: str
    checkliste: str
    abschnitte: list[Abschnitt] = field(default_factory=list)


_ZAUN = re.compile(r"^\s*(?:>\s*)?(```|~~~)")


def _teilen(text: str, stufe: int) -> list[tuple[str, str]]:
    """[(Überschrift, Text samt Überschrift)]; „#“ in Codeblöcken ist keine Überschrift. Der Teil davor hat die Überschrift „“."""
    out: list[tuple[str, list[str]]] = [("", [])]
    zaun, marke = "", "#" * stufe + " "
    for z in text.splitlines(keepends=True):
        if m := _ZAUN.match(z):
            zaun = "" if zaun == m[1] else zaun or m[1]
        elif not zaun and z.startswith(marke):
            out.append((z[len(marke):].strip(), []))
        out[-1][1].append(z)
    return [(t, "".join(zs)) for t, zs in out]


def anleitung_lesen(text: str) -> Anleitung:
    """Die Prüfpunkte aus „Pass 1“ bis „Pass 3“. Passt der Aufbau nicht mehr, sagt die App das, statt halb zu prüfen."""
    text = text.replace("\r\n", "\n")
    v = re.search(r"\*\*Skill version:\*\* *([\d.]+)", text)
    c = re.search(r"\*\*Checklist version:\*\* *(.+)", text)
    teile = {int(m[1]): t for titel, t in _teilen(text, 2) if (m := re.match(r"Pass ([123])\b", titel))}
    if not v or not c or set(teile) != {1, 2, 3}:
        raise AufnahmeFehler("the official review guide has a new structure that this version cannot read")
    a = Anleitung(v[1], c[1].strip())
    for nr in (1, 2, 3):
        for titel, t in _teilen(teile[nr], 3):
            kern = re.sub(r"(?m)^(?:## .*|---)$", "", t).strip()
            if titel or nr == 2:                        # Pass 2 hat keine Unterabschnitte; sonst ist der Teil davor nur Einleitung
                a.abschnitte.append(Abschnitt(titel or "Dynamic Object Validation", kern))
    return a


def portionen(a: Anleitung, zeichen: int) -> list[list[Abschnitt]]:
    """Aufeinanderfolgende Abschnitte zusammenfassen, solange sie zusammen in zeichen passen. Geteilt wird keiner: Seine
    Ausnahmen („niemals melden“) stehen oft weit hinter der Regel."""
    out: list[list[Abschnitt]] = []
    platz = 0
    for x in a.abschnitte:
        if out and len(x.text) <= platz:
            out[-1].append(x)
        else:
            out.append([x])
            platz = zeichen
        platz -= len(x.text)
    return out


# ---------------------------------------------------------------- Bericht
@dataclass
class Fund:
    titel: str
    text: str = ""
    stellen: list[str] = field(default_factory=list)        # „main.js:12“
    bereich: str = ""                                       # Abschnitte der Anleitung, aus denen er stammt


STATUS = {"behoben": "fixed", "offen": "still open", "entfallen": "no longer applicable"}


def _zeile(s: str) -> str:
    return " ".join(str(s).split())


def _absatz(s: str) -> str:
    """Eine Überschrift im Text eines Funds würde den Aufbau des Berichts sprengen."""
    return re.sub(r"(?m)^(\s*)(#+ )", r"\1\\\2", str(s).strip())


def bericht(*, name: str, version: str, repo: str, a: Anleitung, pruefer: str, bestanden: list[str], funde: list[Fund],
            hinweise: list[Fund], vorher: str = "", status: dict[str, str] | None = None, jetzt: datetime.datetime | None = None) -> tuple[str, str]:
    """(Dateiname, Text) im vorgeschriebenen Format. Das Format macht die App, das Modell liefert nur Funde.
    pruefer nennt ehrlich App und Modell, nicht das in der Vorlage genannte Claude."""
    jetzt = jetzt or datetime.datetime.now()
    kopf = [("Report generated", f"{jetzt:%Y-%m-%d %H:%M:%S}"), ("Adapter", f"ioBroker.{name}"), ("Version reviewed", version),
            ("Repository", f"https://github.com/{repo} (tag v{version})"), ("Previous review", vorher or "none"),
            ("Checklist version", a.checkliste), ("Skill version", a.version), ("Reviewer", f"{_zeile(pruefer)} / automated review")]
    nummer = m[0] if (m := re.search(r"V\d+(?:\.\d+)*", a.checkliste)) else a.checkliste

    def liste(funde: list[Fund], kasten: bool) -> str:
        out = []
        for f in funde:
            t = _zeile(f.titel)
            zeilen = [f"#### {t}", *([f"- [ ] {t}"] if kasten else []), *([_absatz(f.text)] if f.text.strip() else [])]
            if f.stellen:
                mehr = len(f.stellen) - 5
                zeilen.append("\n".join(f"- `{_zeile(s)}`" for s in f.stellen[:5]) + (f"\n- and {mehr} more" if mehr > 0 else ""))
            out.append("\n\n".join(zeilen))
        return "\n\n".join(out) or "none"
    alt = "\n".join(f"- {_zeile(t)}: {STATUS[s]}" for t, s in (status or {}).items()) or "No previous review."
    text = "\n\n".join(["  \n".join(f"**{k}:** {w}" for k, w in kopf), "## Status of Previous Review Findings", alt,
                        f"## Full Re-Review Results (Checklist {nummer})",
                        "#### ✅ PASS items", "\n".join(f"- [x] {_zeile(b)}" for b in bestanden) or "none",
                        "#### 🔴 ACTIONABLE FINDINGS", liste(funde, True), "#### ⚠️ OBSERVATIONS", liste(hinweise, False)]) + "\n"
    return f"AdapterReview_{name}_{jetzt:%Y%m%d}_{jetzt:%H%M%S}.md", text


def funde_aus(text: str) -> list[str]:
    """Überschriften der offenen Funde eines früheren Berichts, für die schnelle Nachprüfung."""
    m = re.search(r"(?ms)^#+ *🔴 *ACTIONABLE FINDINGS\s*$(.*?)(?=^#+ *⚠️? *OBSERVATIONS|\Z)", text.replace("\r\n", "\n"))
    return re.findall(r"(?m)^#### +(.+?) *$", m[1]) if m else []
