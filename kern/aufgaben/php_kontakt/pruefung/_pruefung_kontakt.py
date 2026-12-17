"""Prüfung „Kontaktformular prüfen“: startet den eingebauten PHP-Webserver und schickt Anfragen."""
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
ERGEBNIS = []


def frei():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def abruf(adr, daten=None):
    body = urllib.parse.urlencode(daten).encode() if daten is not None else None
    try:
        with urllib.request.urlopen(adr + "/kontakt.php", data=body, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def pruefe(name, fn):
    try:
        ok = fn()
        ERGEBNIS.append((name, bool(ok), ""))
    except Exception as e:  # noqa: BLE001
        ERGEBNIS.append((name, False, f"{type(e).__name__}: {e}"))


def fehler(html):
    m = re.search(r'<ul[^>]*class="fehler"[^>]*>(.*?)</ul>', html, re.S)
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), re.S)] if m else None


def main():
    php = shutil.which("php")
    if not php:
        print("FEHLER: php ist nicht installiert")
        sys.exit(1)
    port = frei()
    srv = subprocess.Popen([php, "-S", f"127.0.0.1:{port}", "-t", str(HIER)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    adr = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        N, E, M = 'Bitte gib deinen Namen an.', 'Bitte gib eine gültige E-Mail-Adresse an.', \
            'Die Nachricht muss mindestens 10 Zeichen lang sein.'
        st, html = abruf(adr)
        pruefe("GET zeigt Formular ohne Fehlerliste", lambda: st == 200 and "<form" in html and fehler(html) is None)
        st1, h1 = abruf(adr, {"name": "  ", "email": "keine-mail", "nachricht": "kurz"})
        pruefe("alle drei Fehler, Status 422", lambda: st1 == 422 and fehler(h1) == [N, E, M])
        st2, h2 = abruf(adr, {"name": "Eva", "email": " eva@example.org ", "nachricht": "123456789"})
        pruefe("nur Nachricht zu kurz (9 Zeichen)", lambda: st2 == 422 and fehler(h2) == [M])
        pruefe("Werte bleiben im Formular", lambda: 'value="Eva"' in h2 and "123456789</textarea>" in h2)
        st3, h3 = abruf(adr, {"name": "  Eva ", "email": "eva@example.org", "nachricht": "Ünïcödé 10!"})
        pruefe("gültig: Danke-Text, Status 200, kein Formular",
               lambda: st3 == 200 and '<p class="danke">Danke, Eva!</p>' in h3 and "<form" not in h3)
        st4, h4 = abruf(adr, {"name": "<b>X</b>", "email": "x@example.org", "nachricht": "Hallo Welt, wie geht es?"})
        pruefe("Name wird maskiert (Danke)", lambda: st4 == 200 and "Danke, &lt;b&gt;X&lt;/b&gt;!" in h4 and "<b>X</b>" not in h4)
        st5, h5 = abruf(adr, {"name": '"><script>alert(1)</script>', "email": "x", "nachricht": "kurz"})
        pruefe("Eingaben im Formular maskiert", lambda: st5 == 422 and "<script>alert(1)</script>" not in h5)
        st6, h6 = abruf(adr, {"email": "eva@example.org", "nachricht": "Fehlender Name im Formular"})
        pruefe("fehlendes Feld gilt als leer", lambda: st6 == 422 and fehler(h6) == [N])
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except subprocess.TimeoutExpired:
            srv.kill()
    ok = sum(1 for _, g, _ in ERGEBNIS if g)
    print(f"TEILPUNKTE: {ok}/{len(ERGEBNIS)}")
    bad = [(n, i) for n, g, i in ERGEBNIS if not g]
    if bad:
        print(f"FEHLER: {bad[0][0]}" + (f" – {bad[0][1]}" if bad[0][1] else "")[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
