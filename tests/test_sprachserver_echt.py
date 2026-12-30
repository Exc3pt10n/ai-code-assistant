"""Sprachserver gegen die echten Server (pyright, typescript-language-server) – nicht gegen den nachgebauten.

Laufen nur, wenn die Server installiert sind. Mit KERN_LSP_ECHT=1 (eigener CI-Lauf auf Windows) wird nichts
übersprungen: fehlt ein Server, schlägt der Test fehl.
"""
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, sprachserver  # noqa: E402
from kern.project import Project  # noqa: E402

ECHT = bool(os.environ.get("KERN_LSP_ECHT"))
need_pyright = pytest.mark.skipif(not ECHT and not shutil.which("pyright-langserver"), reason="pyright nicht installiert")
need_ts = pytest.mark.skipif(not ECHT and not shutil.which("typescript-language-server"),
                             reason="typescript-language-server nicht installiert")


@pytest.fixture
def echt(monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    for k in ("KERN_LSP_PY", "KERN_LSP_TS"):
        monkeypatch.delenv(k, raising=False)
    sprachserver._broken.clear()
    yield
    sprachserver.close_all()
    sprachserver._broken.clear()


def _write(root: Path, files: dict):
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")


def _children(pid: int) -> list:
    """Alle Nachfahren eines Prozesses (psutil; ohne psutil unter Linux/macOS über die Prozessgruppe)."""
    try:
        import psutil
    except ImportError:
        if os.name == "nt":
            pytest.fail("psutil fehlt – unter Windows für diese Prüfung nötig (pip install psutil)")
        return [("pgid", pid)]
    try:
        return psutil.Process(pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return []


def _lives(proc) -> bool:
    import psutil
    try:
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):     # gerade beendet
        return False


def _all_gone(children, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        alive = []
        for c in children:
            if isinstance(c, tuple):              # Prozessgruppe (Linux/macOS ohne psutil)
                try:
                    os.killpg(c[1], 0)
                    alive.append(c)
                except (ProcessLookupError, PermissionError):
                    pass
            elif _lives(c):
                alive.append(c)
        if not alive:
            return True
        time.sleep(0.2)
    return False


def _start_cmd_ok(cmd: list[str]):
    """Unter Windows liefert shutil.which für npm-Programme einen .CMD-Starter – der muss gefunden werden."""
    assert cmd and Path(cmd[0]).is_file(), cmd
    if os.name == "nt" and Path(cmd[0]).suffix.lower() in (".cmd", ".bat"):
        assert Path(cmd[0]).is_absolute()


@need_pyright
def test_echtes_pyright_verwendungen_und_typfehler(tmp_path, echt):
    cmd = sprachserver.find_server("py", tmp_path)
    _start_cmd_ok(cmd)
    _write(tmp_path, {"shop/__init__.py": "", "shop/repo.py": "def find_user(uid: int) -> int:\n    return uid\n",
                      "shop/service.py": "from shop.repo import find_user\n\n\ndef load():\n    return find_user(1)\n"})
    refs = sprachserver.references(tmp_path, "shop/repo.py", "find_user")
    assert refs and ("shop/service.py", 5) in refs
    old = (tmp_path / "shop/service.py").read_text(encoding="utf-8")
    new = old.replace("find_user(1)", "find_user('x')")
    used, issues = lint.check(tmp_path, {"shop/service.py": (old, new)}, lsp=True)
    assert [(i.line, i.code) for i in issues if i.tool == "Sprachserver"] == [(5, "reportArgumentType")]


@need_pyright
def test_aenderungen_von_aussen_ergeben_keine_falschen_fehler(tmp_path, echt):
    """Gesehen 28.12.2026: Nach `git checkout` oder einer Änderung im Editor kannte pyright den neuen Stand nicht."""
    preise, lager = "def rabatt():\n    return 1\n", "import preise\n\nprint(preise)\n"
    neu = lager.replace("import preise\n", "import preise\nfrom preise import eilig\n", 1)
    _write(tmp_path, {"preise.py": preise, "lager.py": lager})
    p = Project(str(tmp_path))
    p.refresh()

    def fehler(**mehr):
        _used, issues = sprachserver.type_errors(tmp_path, {"lager.py": (lager, neu), **mehr}, {"lager.py": None})
        return [msg for rel, _ln, _code, msg in issues if rel == "lager.py"]
    assert fehler() and "eilig" in fehler()[0]
    mit = preise + "\n\ndef eilig():\n    return 2\n"
    # beide Dateien in einem Auftrag, die benutzende zuerst
    (tmp_path / "preise.py").write_text(mit, encoding="utf-8")
    assert fehler(**{"preise.py": (preise, mit)}) == []
    # der Server hat preise.py jetzt offen; von außen zurückgesetzt und wieder ergänzt
    (tmp_path / "preise.py").write_text(preise, encoding="utf-8")
    p.refresh()
    assert fehler()
    (tmp_path / "preise.py").write_text(mit, encoding="utf-8")
    p.refresh()
    assert fehler() == []


@need_ts
def test_echter_typescript_server_verwendungen_und_typfehler(tmp_path, echt):
    cmd = sprachserver.find_server("ts", tmp_path)
    _start_cmd_ok(cmd)
    _write(tmp_path, {"tsconfig.json": '{"compilerOptions": {"strict": true, "target": "es2020", "module": "commonjs"}}\n',
                      "src/rechnen.ts": "export function doppelt(x: number): number {\n  return 2 * x;\n}\n",
                      "src/app.ts": "import { doppelt } from './rechnen';\n\nexport const y = doppelt(2);\n"})
    refs = sprachserver.references(tmp_path, "src/rechnen.ts", "doppelt")
    assert refs and ("src/app.ts", 3) in refs
    old = (tmp_path / "src/app.ts").read_text(encoding="utf-8")
    new = old.replace("doppelt(2)", "doppelt('zwei')")
    used, issues = lint.check(tmp_path, {"src/app.ts": (old, new)}, lsp=True)
    assert [(i.line, i.code) for i in issues if i.tool == "Sprachserver"] == [(3, "2345")], issues


@need_ts
def test_typescript_ohne_fehler_wartet_nicht_auf_das_zeitlimit(tmp_path, echt):
    """Gesehen 28.12.2026: Ohne neue Meldungen lief das Zeitlimit ab; nach zwei Prüfungen galt der Server als kaputt."""
    alt = "export const y: number = 1;\n"
    _write(tmp_path, {"tsconfig.json": '{"compilerOptions": {"strict": true}}\n', "a.ts": alt})
    for i in range(4):
        t0 = time.monotonic()
        used, issues = sprachserver.type_errors(tmp_path, {"a.ts": (alt, alt + f"export const z{i} = {i};\n")}, {"a.ts": None})
        assert used and not issues
        assert not i or time.monotonic() - t0 < 5
    _used, issues = sprachserver.type_errors(tmp_path, {"a.ts": (alt, alt + "export const s: string = 1;\n")}, {"a.ts": None})
    assert [(ln, code) for _rel, ln, code, _msg in issues] == [(2, "2322")]


@need_pyright
def test_pfad_mit_umlaut_und_leerzeichen(tmp_path, echt):
    root = tmp_path / "Mein Projekt ä"
    _write(root, {"a.py": "def gruss() -> str:\n    return 'hi'\n", "b.py": "from a import gruss\n\nprint(gruss())\n"})
    refs = sprachserver.references(root, "a.py", "gruss")
    assert refs and ("b.py", 3) in refs


@pytest.mark.parametrize("lang", [pytest.param("py", marks=need_pyright), pytest.param("ts", marks=need_ts)])
@pytest.mark.parametrize("force", [False, True])
def test_prozessbaum_wird_beendet(tmp_path, echt, lang, force):
    """Normal (shutdown/exit) und erzwungen (taskkill /T bzw. Prozessgruppe): kein Node-Prozess bleibt übrig."""
    _write(tmp_path, {"a.py": "x = 1\n", "a.ts": "export const x = 1;\n"})
    c = sprachserver.get(tmp_path, lang)
    assert c is not None and c.alive
    c.wait_ready(15)
    kids = _children(c.proc.pid)
    if force:
        c.close(force=True)
        if c.proc.poll() is None:
            sprachserver._kill_tree(c.proc)
    else:
        sprachserver.close_root(tmp_path)
    assert c.proc.poll() is not None
    assert _all_gone(kids), kids


@pytest.mark.skipif(not shutil.which("intelephense"), reason="intelephense nicht installiert")
def test_wordpress_functions_are_not_reported_as_unknown(tmp_path, echt, monkeypatch):
    monkeypatch.delenv("KERN_LSP_PHP", raising=False)
    kopf = "<?php\nnamespace Muster;\n\ndefined( 'ABSPATH' ) || exit;\n\n"
    alt = kopf + "function start(): void {\n\tadd_action( 'init', 'Muster\\\\los' );\n}\n"
    neu = alt + "\nfunction seite(): string {\n\treturn (string) \\get_permalink( 1 );\n}\n"
    _write(tmp_path, {"plugin.php": neu, "shop.php": kopf})
    c = sprachserver.get(tmp_path, "php")            # Einlesen dauert auf einem ausgelasteten Rechner länger als das Zeitlimit der Prüfung
    assert c is not None and c.wait_ready(60)
    used, issues = lint.check(tmp_path, {"plugin.php": (alt, neu)}, lsp=True)
    assert sprachserver.get(tmp_path, "php") is c
    assert any("intelephense" in u for u in used) and issues == []
    # Ein Tippfehler fällt weiter auf, solange dem Server sonst nichts fehlt
    falsch = neu.replace("get_permalink", "get_permalnk")
    assert ["get_permalnk" in i.msg for i in lint.check(tmp_path, {"plugin.php": (alt, falsch)}, lsp=True)[1]] == [True]
    # WooCommerce kennt der Server nicht: War schon vorher etwas unbekannt, sagen weitere unbekannte Namen nichts
    woo = kopf + "function preis() {\n\treturn wc_get_product( 1 );\n}\n"
    mehr = woo + "\nfunction titel( \\WC_Product $p ): string {\n\treturn get_woocommerce_currency();\n}\n"
    assert lint.check(tmp_path, {"shop.php": (woo, mehr)}, lsp=True)[1] == []
