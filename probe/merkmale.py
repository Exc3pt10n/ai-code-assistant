"""Messung der neuen Funktionen von AI Code Assistant: Nachtschicht mit Beweisprüfung und Projekt-Eichung.

Wird von vergleich.py nach dem Vergleich mit Claude Code gestartet, mit dem Python der App. Es laufen die echten Funktionen
der App, nur ohne Fenster. Eigene Einstellungen und Chats des Nutzers bleiben unberührt (KERN_HOME zeigt in diesen Ordner).

1. Nachtschicht: jede Python-Aufgabe als geplanter Auftrag mit bis zu drei Versuchen. Jeder Versuch wird danach verdeckt geprüft.
   Das beantwortet: Lösen drei Versuche mehr als einer? Stimmt „belegt“?
2. Projekt-Eichung an einem offenen Python-Projekt (more-itertools, MIT): Aufgaben aus der Git-Historie, zwei Modelle, zwei Läufe."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
APP, MODELL, CTX, OLLAMA = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
sys.path.insert(0, APP)
ORT, AUS = HIER / "merkmale", HIER / "merkmale" / "ergebnisse"
VERSUCH = int(os.environ.get("MERKMALE_VERSUCH", 15 * 60))        # Sekunden je Versuch der Nachtschicht
BUDGET = int(os.environ.get("MERKMALE_BUDGET", 8 * 3600))         # danach beginnt nichts Neues mehr
NUR = [x for x in os.environ.get("MERKMALE_NUR", "").split(",") if x]
T0 = time.monotonic()

from kern import __version__, beweis, compare, eichung, geplant, server     # noqa: E402
from kern.config import Settings                                            # noqa: E402
from kern.project import NO_WINDOW                                          # noqa: E402

geplant.MAX_DAUER = VERSUCH


def sag(text):
    print(text, flush=True)
    AUS.mkdir(parents=True, exist_ok=True)
    with open(AUS / "protokoll.txt", "a", encoding="utf-8") as f:
        f.write(time.strftime("%d.%m. %H:%M:%S  ") + text + "\n")


def lesen(f, sonst=None):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return sonst


def schreiben(f, daten):
    f.parent.mkdir(parents=True, exist_ok=True)
    neu = f.with_name(f.name + ".neu")
    neu.write_text(json.dumps(daten, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(neu, f)


def git(ordner, *a, roh=False):
    r = subprocess.run(["git", *a], cwd=ordner, capture_output=True, creationflags=NO_WINDOW if os.name == "nt" else 0)
    if r.returncode:
        raise RuntimeError(f"git {a[0]}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
    return r.stdout if roh else r.stdout.decode("utf-8", "replace").strip()


def weg(ordner):
    def frei(f, p, _):
        os.chmod(p, 0o700)
        f(p)
    if ordner.exists():
        shutil.rmtree(ordner, onerror=frei)


def vorbei():
    return time.monotonic() - T0 > BUDGET


def repo_anlegen(ziel, dateien):
    weg(ziel)
    compare.write_project(ziel, dateien)
    git(ziel, "init", "-q", "-b", "main")
    for k, v in (("user.name", "Vergleich"), ("user.email", "vergleich@example.invalid"), ("core.autocrlf", "false"),
                 ("commit.gpgsign", "false"), ("core.longpaths", "true")):
        git(ziel, "config", k, v)
    git(ziel, "add", "-A", "-f")
    git(ziel, "commit", "-q", "--no-verify", "-m", "Ausgangsstand")


# ---------------------------------------------------------------- 1. Nachtschicht und Beweisprüfung
def python_aufgaben():
    out = [t for s in ("standard", "sammlung", "schwer", "sehrschwer") for t in compare.tasks_for(s)
           if t.get("sprache") == "Python" and t["id"] != "frage"]
    return [t for t in out if not NUR or t["id"] in NUR]


def verdeckt_pruefen(aufgabe, projekt, commit):
    """Stand eines Versuchs in einem eigenen Ordner bewerten. Ohne Commit hat der Versuch nichts geändert."""
    ziel = ORT / "pruefen" / aufgabe["id"]
    weg(ziel)
    git(projekt, "worktree", "prune")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    git(projekt, "worktree", "add", "-q", "--detach", str(ziel), commit or "main")
    try:
        ok, text, punkte = compare.grade_points(aufgabe, ziel, "")
        return {"richtig": ok, "punkte": punkte, "pruefung": str(text)[:400]}
    finally:
        weg(ziel)
        git(projekt, "worktree", "prune")


def nachtschicht(app):
    aufgaben = python_aufgaben()
    offen = [t for t in aufgaben if (lesen(AUS / "nachtschicht" / f"{t['id']}.json") or {}).get("app") != __version__]
    sag(f"\nNachtschicht mit Beweisprüfung: noch {len(offen)} von {len(aufgaben)} Aufgaben, je bis zu 3 Versuche.")
    for t in offen:
        if vorbei():
            return False
        sag(f"  {t['titel']} …")
        projekt = ORT / "projekte" / t["id"]
        repo_anlegen(projekt, compare.start_files(t))
        versuche, echt = [], app.geplant._versuch

        def merken(*a, _echt=echt, _versuche=versuche):
            v, lauf, sichern = _echt(*a)
            stats = next((e.get("stats") or {} for e in reversed(lauf.events if lauf else []) if e.get("type") == "turn_end"), {})
            _versuche.append({**{k: v.get(k) for k in ("nr", "status", "text", "commit", "base", "note", "befund", "sekunden", "modell", "dateien")},
                              "modell_sekunden": round((stats.get("total_ms") or 0) / 1000), "aufrufe": len(stats.get("calls") or []),
                              "hinweise": [e.get("text") for e in (lauf.events if lauf else []) if e.get("type") == "notice"][:60]})
            return v, lauf, sichern
        app.geplant._versuch = merken
        t0 = time.time()
        try:
            jid = app.geplant.sichern({"project": str(projekt), "text": t["prompt"], "mode": "zweig", "kind": "taeglich", "time": "02:00",
                                       "versuche": 3})
            app.geplant.jetzt(jid)
            while app.geplant._thread.is_alive():
                app.geplant._thread.join(1)
            letzter = next(j for j in app.geplant.ansicht()["jobs"] if j["id"] == jid).get("last") or {}
        finally:
            app.geplant._versuch = echt
        if not versuche or all(v["status"] == "fehler" for v in versuche):
            raise RuntimeError(f"{t['id']}: {letzter.get('text') or letzter.get('label') or 'kein Versuch'}")
        for v in versuche:
            if v["commit"]:
                (AUS / "nachtschicht").mkdir(parents=True, exist_ok=True)
                (AUS / "nachtschicht" / f"{t['id']}-{v['nr']}.diff").write_bytes(git(projekt, "diff", "main", v["commit"], roh=True))
            v.update(verdeckt_pruefen(t, projekt, v["commit"]))
        app.geplant.loeschen(jid)
        gewaehlt = next((v for v in versuche if v["nr"] == letzter.get("gewaehlt")), versuche[0])
        schreiben(AUS / "nachtschicht" / f"{t['id']}.json", {
            "app": __version__, "aufgabe": t["id"], "sekunden": round(time.time() - t0), "gewaehlt": gewaehlt["nr"],
            "einer_richtig": versuche[0]["richtig"], "gewaehlt_richtig": gewaehlt["richtig"], "letzter": letzter, "versuche": versuche})
        sag(f"    {len(versuche)} Versuch(e), Befund: {(gewaehlt['befund'] or {}).get('status') or 'keiner'}, "
            f"{(time.time() - t0) / 60:.1f} Minuten")
    return True


# ---------------------------------------------------------------- 2. Projekt-Eichung
def zweites_modell(backend):
    """Installiertes lokales Modell, das dem ersten in der Größe am nächsten kommt; sonst dasselbe ohne Nachdenken."""
    from kern.backends import is_cloud_model
    alle = [m for m in backend.list_models() if not is_cloud_model(m["name"]) and not m["name"].startswith("vergleich-claude")]
    basis = next((m["size_gb"] for m in alle if m["name"] == MODELL), None) or 14
    passend = []
    for m in alle:
        if m["name"] == MODELL or not m.get("size_gb") or not 3 <= m["size_gb"] <= max(basis * 1.15, basis + 1):
            continue
        try:
            koennen = compare_faehigkeiten(m["name"])
        except (OSError, ValueError):
            continue
        if "completion" in koennen and "tools" in koennen:
            passend.append(m)
    passend.sort(key=lambda m: abs(m["size_gb"] - basis))
    return passend[0]["name"] if passend else MODELL + compare.NOTHINK


def compare_faehigkeiten(name):
    import urllib.request
    req = urllib.request.Request(OLLAMA + "/api/show", json.dumps({"model": name}).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
        return json.loads(r.read()).get("capabilities") or []


def projekt_eichung(app):
    if (lesen(AUS / "eichung.json") or {}).get("app") == __version__:
        return True
    root = ORT / "more-itertools"
    if not (root / ".git").is_dir():
        weg(root)
        git(ORT, "clone", "-q", "-b", "master", str(ORT / "more-itertools.bundle"), str(root))
    root = root.resolve()
    modelle = lesen(ORT / "modelle.json")
    if not modelle:
        modelle = [MODELL, zweites_modell(app.backend)]
        schreiben(ORT / "modelle.json", modelle)
    ende = lambda: vorbei()                                                 # noqa: E731
    suche = lesen(AUS / "eichung-suche.json")
    if not suche or suche.get("app") != __version__ or not eichung.aufgaben(root):
        sag("\nProjekt-Eichung: Aufgaben in der Git-Historie suchen (10 bis 40 Minuten) …")
        t0 = time.time()
        r = eichung.finden(root, lambda s: None, ende,
                           hoechstens=int(os.environ.get("MERKMALE_AUFGABEN", eichung.MAX_AUFGABEN)),
                           formuliere=lambda d: eichung.formulieren(d, app.backend, MODELL, CTX, ende))
        if ende():
            return False
        suche = {"app": __version__, "sekunden": round(time.time() - t0), **r}
        schreiben(AUS / "eichung-suche.json", suche)
        sag(f"  {r['gefunden']} Aufgaben aus {r['geprueft']} Commits, {(time.time() - t0) / 60:.0f} Minuten")
    for a in eichung.aufgaben(root):
        eichung.aendern(root, a["nr"], bestaetigt=True)                     # sonst bestätigt das der Nutzer in der App
    schreiben(AUS / "eichung-aufgaben.json", eichung.aufgaben(root))
    eichung.AKTIV = root
    sag(f"\nProjekt-Eichung: {' gegen '.join(compare.label(m) for m in modelle)}, je Aufgabe zwei Läufe.")

    def melde(e):
        if e.get("phase") == "aufgabe_fertig":
            sag(f"  {e['done']} von {e['total']}: {compare.label(e['model'])}, {e['task']}: {e['seconds'] / 60:.1f} Minuten")
            schreiben(AUS / "eichung-stand.json", lesen(eichung.ordner(root) / "stand.json"))
    # Erst ein Lauf mit beiden Modellen, dann der zweite: So ist auch ein Abbruch auswertbar. Fertige Läufe werden übernommen.
    fertig = eichung.Zwischenstand.fertig
    eichung.Zwischenstand.fertig = lambda self: None
    t0 = time.time()
    try:
        for laeufe in (1, 2):
            erg = compare.run(app.backend, app.settings, modelle, melde, ende, repeats=laeufe, suite="projekt")
            if ende():
                return False
            schreiben(AUS / f"eichung-lauf{laeufe}.json", erg)
    finally:
        eichung.Zwischenstand.fertig = fertig
    schreiben(AUS / "eichung.json", {"app": __version__, "modelle": modelle, "sekunden_dieser_start": round(time.time() - t0),
                                     "empfehlung": eichung.auswerten(erg), "teilen": eichung.teilen(erg, __version__), "ergebnisse": erg})
    return True


def main():
    einst = Path(os.environ["KERN_HOME"]) / "settings.json"
    schreiben(einst, {**(lesen(einst) or {}), "model": MODELL, "ollama_url": OLLAMA, "language": "de", "web_access": "aus", "auto_update": False,
                      "unload_on_exit": False, "ctx_auto": False, "num_ctx": CTX, "beweis": True})
    app = server.App(Settings())
    schreiben(AUS / "umgebung.json", {"app": __version__, "modell": MODELL, "gedaechtnis": CTX, "versuch": VERSUCH, "system": sys.platform,
                                      "python": compare.python_cmd(), "schreibschutz": beweis._schutz_da()})
    fertig = True
    try:
        for name, f in (("Nachtschicht", nachtschicht), ("Projekt-Eichung", projekt_eichung)):
            try:
                if not f(app):
                    fertig = False
                    sag("Für heute ist Schluss. START.cmd macht beim nächsten Öffnen mit dem Rest weiter.")
                    break
            except Exception as e:  # noqa: BLE001 – die andere Messung soll trotzdem laufen
                import traceback
                fertig = False
                sag(f"  {name} angehalten: {type(e).__name__}: {e}")
                with open(AUS / "fehler.txt", "a", encoding="utf-8") as fh:
                    fh.write(time.strftime("%d.%m. %H:%M:%S ") + name + "\n" + traceback.format_exc() + "\n")
    finally:
        app.geplant.beenden(30)
        logs = Path(os.environ["KERN_HOME"]) / "logs"
        for p in list(logs.glob("*.log"))[:5] if logs.is_dir() else []:
            shutil.copy2(p, AUS / p.name)
    return 0 if fertig else 3


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 130
    sys.stdout.flush()
    os._exit(code)              # Hintergrundfäden der App nicht abwarten
