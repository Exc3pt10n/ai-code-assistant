"""Umfang „groß“ im Modellvergleich: Testprojekt Pygments (kern/grossprojekt.py).

Die Tests mit dem echten Projekt laden das Archiv herunter (einmal je Testlauf) und werden ohne Netz
übersprungen. Mit KERN_GROSS_ARCHIV=<pfad/zu/pygments-2.21.0.tar.gz> geht es auch ohne Download.
"""
import io
import os
import shutil
import tarfile
import time
import urllib.error
from pathlib import Path

import pytest

from kern import compare, grossprojekt

# ---------------------------------------------------------------- Musterlösungen (nur für Tests)

FILTER_KLASSE = '''class RemoveCommentsFilter(Filter):
    """Remove comments from the token stream.

    Tokens of type ``Comment`` and its subtypes are dropped. Preprocessor
    directives and hashbang lines (``Comment.Preproc``, ``Comment.PreprocFile``
    and ``Comment.Hashbang``) are kept by default.

    Options accepted:

    `keep_preproc` : bool
       Keep preprocessor directives and hashbang lines. The default is
       ``True``.

    .. versionadded:: 2.22
    """

    def __init__(self, **options):
        Filter.__init__(self, **options)
        self.keep_preproc = get_bool_opt(options, 'keep_preproc', True)

    def filter(self, lexer, stream):
        for ttype, value in stream:
            if ttype in Comment:
                kept = ttype in Comment.Preproc or ttype in Comment.PreprocFile \\
                    or ttype in Comment.Hashbang
                if not (self.keep_preproc and kept):
                    continue
            yield ttype, value


FILTERS = {
'''

FILTER_TEST = '''        assert '\\U000027f9' == tokens[4][1]

    def test_removecomments(self):
        from pygments.token import Comment
        lx = lexers.PythonLexer()
        lx.add_filter('removecomments')
        text = '#!/usr/bin/env python\\nx = 1  # weg\\n'
        tokens = list(lx.get_tokens(text))
        assert ''.join(t[1] for t in tokens) == '#!/usr/bin/env python\\nx = 1  \\n'
        assert not any(t[0] in Comment.Single for t in tokens)
        lx = lexers.PythonLexer()
        lx.add_filter('removecomments', keep_preproc=False)
        assert ''.join(t[1] for t in lx.get_tokens(text)) == '\\nx = 1  \\n'
'''

LOESUNGEN = {
    "gross_stile": [
        ("pygments/style.py", "ndef = _styles.get(token, None)", "ndef = _styles.get(token.parent, None)"),
    ],
    "gross_filter": [
        ("pygments/filters/__init__.py", "FILTERS = {\n", FILTER_KLASSE),
        ("pygments/filters/__init__.py", "    'symbols':        SymbolFilter,\n",
         "    'symbols':        SymbolFilter,\n    'removecomments': RemoveCommentsFilter,\n"),
        ("tests/test_basic_api.py", "        assert '\\U000027f9' == tokens[4][1]\n", FILTER_TEST),
    ],
    "gross_optionen": [
        ("pygments/util.py", "def get_choice_opt(options, optname, allowed, default=None, normcase=False):",
         "def get_choice_opt(options, optname, *, allowed, default=None, ignore_case=False):"),
        ("pygments/util.py", "    if normcase:\n", "    if ignore_case:\n"),
        ("pygments/filters/__init__.py", "get_choice_opt(options, 'lang',\n                              ['isabelle', 'latex'], 'isabelle')",
         "get_choice_opt(options, 'lang',\n                              allowed=['isabelle', 'latex'], default='isabelle')"),
        ("pygments/filters/__init__.py",
         "get_choice_opt(options, 'case',\n                              ['lower', 'upper', 'capitalize'], 'lower')",
         "get_choice_opt(options, 'case',\n                              allowed=['lower', 'upper', 'capitalize'], default='lower')"),
        ("pygments/lexers/dotnet.py", "get_choice_opt(options, 'unicodelevel', list(self.tokens), 'basic')",
         "get_choice_opt(options, 'unicodelevel', allowed=list(self.tokens), default='basic')"),
        ("pygments/lexers/dotnet.py", "get_choice_opt(options, 'unicodelevel', list(self.tokens),\n                               'basic')",
         "get_choice_opt(options, 'unicodelevel', allowed=list(self.tokens),\n                               default='basic')"),
        ("pygments/lexers/typst.py", "options, 'start', ['markup', 'code', 'math'], 'markup', True)",
         "options, 'start', allowed=['markup', 'code', 'math'], default='markup', ignore_case=True)"),
        ("pygments/lexers/special.py", "['', 'none', 'gz', 'bz2'], '')", "allowed=['', 'none', 'gz', 'bz2'], default='')"),
        ("pygments/formatters/other.py", "['', 'none', 'gz', 'bz2'], '')", "allowed=['', 'none', 'gz', 'bz2'], default='')"),
        ("pygments/formatters/terminal.py", "['light', 'dark'], 'light')", "allowed=['light', 'dark'], default='light')"),
        ("pygments/formatters/irc.py", "['light', 'dark'], 'light')", "allowed=['light', 'dark'], default='light')"),
        ("pygments/formatters/img.py",
         "options, 'image_format', ['png', 'jpeg', 'gif', 'bmp'],\n            self.default_image_format, normcase=True)",
         "options, 'image_format', allowed=['png', 'jpeg', 'gif', 'bmp'],\n"
         "            default=self.default_image_format, ignore_case=True)"),
        ("tests/test_util.py", "get_choice_opt({}, 'a', ['foo', 'bar'], 'bar')",
         "get_choice_opt({}, 'a', allowed=['foo', 'bar'], default='bar')"),
        ("tests/test_util.py", "get_choice_opt({}, 'a', ['foo', 'bar'], 'Bar', True)",
         "get_choice_opt({}, 'a', allowed=['foo', 'bar'], default='Bar', ignore_case=True)"),
        ("tests/test_util.py", "                  ['foo', 'bar'], 'baz')",
         "                  allowed=['foo', 'bar'], default='baz')"),
    ],
}


def loesung_anwenden(d: Path, task_id: str):
    for rel, alt, neu in LOESUNGEN[task_id]:
        f = d / rel
        inhalt = f.read_bytes().decode("utf-8")
        assert inhalt.count(alt) == 1, (rel, alt)
        f.write_bytes(inhalt.replace(alt, neu).encode("utf-8"))


# ---------------------------------------------------------------- sicheres Entpacken (ohne Netz)

def _tar(pfad: Path, eintraege):
    """eintraege: (name, art, inhalt/ziel) mit art in file, dir, sym, lnk."""
    with tarfile.open(pfad, "w:gz") as tf:
        for name, art, daten in eintraege:
            ti = tarfile.TarInfo(name)
            if art == "file":
                ti.size = len(daten)
                tf.addfile(ti, io.BytesIO(daten))
                continue
            ti.type = {"dir": tarfile.DIRTYPE, "sym": tarfile.SYMTYPE, "lnk": tarfile.LNKTYPE}[art]
            if art in ("sym", "lnk"):
                ti.linkname = daten
            tf.addfile(ti)


def test_sicher_entpacken_normales_archiv(tmp_path):
    arch = tmp_path / "ok.tar.gz"
    _tar(arch, [("proj-1.0/", "dir", None), ("proj-1.0/a.py", "file", b"x = 1\n"),
                ("proj-1.0/pkg/b.txt", "file", b"\xff\x00binaer")])
    summe, n = grossprojekt.sicher_entpacken(arch, tmp_path / "ziel")
    assert n == 2
    assert (tmp_path / "ziel" / "a.py").read_bytes() == b"x = 1\n"
    assert (tmp_path / "ziel" / "pkg" / "b.txt").read_bytes() == b"\xff\x00binaer"
    assert summe == grossprojekt.inhalt_sha256_von(tmp_path / "ziel")
    # gleicher Inhalt, andere Packung → gleiche Prüfsumme
    arch2 = tmp_path / "ok2.tar.gz"
    _tar(arch2, [("anders/pkg/b.txt", "file", b"\xff\x00binaer"), ("anders/a.py", "file", b"x = 1\n")])
    assert grossprojekt.sicher_entpacken(arch2, tmp_path / "ziel2")[0] == summe


@pytest.mark.parametrize("eintraege", [
    [("proj/", "dir", None), ("proj/../../boese.py", "file", b"x")],
    [("proj/a.py", "file", b"x"), ("../boese.py", "file", b"x")],
    [("/etc/boese", "file", b"x")],
    [("proj/a.py", "file", b"x"), ("proj/link", "sym", "../../etc/passwd")],
    [("proj/a.py", "file", b"x"), ("proj/hart", "lnk", "proj/a.py")],
    [("proj/a.py", "file", b"x"), ("anderer/b.py", "file", b"x")],
    [("proj/C:/boese.py", "file", b"x")],
])
def test_sicher_entpacken_lehnt_boese_archive_ab(tmp_path, eintraege):
    arch = tmp_path / "boese.tar.gz"
    _tar(arch, eintraege)
    with pytest.raises(ValueError):
        grossprojekt.sicher_entpacken(arch, tmp_path / "ziel")
    assert not (tmp_path / "boese.py").exists() and not (tmp_path.parent / "boese.py").exists()


def test_umfang_gross_ohne_download():
    assert compare.SUITES["gross"]["titel"] == "Großes Projekt"
    assert compare.SUITES["gross"]["zeitlimit"] >= 900
    hinweis = next(s["hinweis"] for s in compare.suites_info() if s["id"] == "gross")
    assert "Pygments" in hinweis and "2.796 Dateien" in hinweis
    tasks = compare.tasks_for("gross")
    assert [t["id"] for t in tasks] == ["gross_filter", "gross_optionen", "gross_stile"]
    for t in tasks:
        assert t["gross"] and t["prompt"] and t["titel"] and t["pruefung"]["mit"] == "python"
        assert t["pruefung"]["datei"] in grossprojekt.aufgaben.check_files(t)
        assert t["pruefung"]["datei"].startswith("_pruefung_")
    info = next(s for s in compare.suites_info() if s["id"] == "gross")
    assert info["anzahl"] == 3 and info["sprachen"] == {"Python": 3}
    assert grossprojekt.PROJEKT["lizenz"] in ("BSD-2-Clause", "BSD-3-Clause", "MIT", "Apache-2.0")
    assert grossprojekt.PROJEKT["dateien"] >= 500 and grossprojekt.PROJEKT["bytes"] <= 15_000_000


class LeerBackend:
    name = "test"

    def warmup(self, model, num_ctx=None, messages=None, tools=None):
        pass

    def ps(self):
        return []

    def chat(self, *a, **k):
        raise AssertionError("ohne Testprojekt darf kein Modell gefragt werden")


def test_ohne_netz_werden_aufgaben_uebersprungen(tmp_path, monkeypatch):
    def kein_netz(*a, **k):
        raise urllib.error.URLError("Name or service not known")
    monkeypatch.setattr(grossprojekt.urllib.request, "urlopen", kein_netz)
    from kern.config import Settings
    events = []
    res = compare.run(LeerBackend(), Settings(tmp_path / "e.json"), ["m"], events.append, lambda: False,
                      suite="gross")[0]
    assert res["skipped"] == 3 and res["attempts"] == 0 and res["solved"] == 0
    t = res["tasks"][0]
    assert t["skipped"] and t["detail"].startswith("übersprungen – Testprojekt Pygments 2.21.0 konnte nicht geladen")
    texte = [e["text"] for e in events if e.get("phase") == "testprojekt"]
    assert texte and texte[0].startswith("Lade Testprojekt Pygments 2.21.0 … (") and texte[0].endswith(" MB)")


def test_write_project_mit_bytes(tmp_path):
    files = {f"d{i % 20}/f{i}.bin": bytes([i % 256]) * 50 for i in range(600)}
    files["text.py"] = "x = 'ä'\n"
    t0 = time.perf_counter()
    compare.write_project(tmp_path / "p", files)
    assert time.perf_counter() - t0 < 20
    assert (tmp_path / "p" / "d3" / "f3.bin").read_bytes() == bytes([3]) * 50
    assert (tmp_path / "p" / "text.py").read_text(encoding="utf-8") == "x = 'ä'\n"


# ---------------------------------------------------------------- die drei Aufgaben am echten Projekt

@pytest.fixture(scope="module")
def projekt_cache(tmp_path_factory):
    ziel = tmp_path_factory.mktemp("gross_cache")
    lokal = os.environ.get("KERN_GROSS_ARCHIV")
    if lokal:
        shutil.copyfile(lokal, ziel / "archiv.tar.gz")
    try:
        grossprojekt.bereitstellen(ziel=ziel)
    except grossprojekt.NichtVerfuegbar as e:
        pytest.skip(f"Testprojekt nicht verfügbar: {e}")
    return ziel


def test_testprojekt_vollstaendig(projekt_cache):
    files = grossprojekt.original_files(projekt_cache)
    assert len(files) == grossprojekt.PROJEKT["dateien"] >= 500
    assert grossprojekt.bereit(projekt_cache)
    # zweiter Aufruf lädt nicht neu
    assert grossprojekt.bereitstellen(ziel=projekt_cache) == grossprojekt.projekt_ordner(projekt_cache)


@pytest.mark.parametrize("task_id", ["gross_stile", "gross_filter", "gross_optionen"])
def test_aufgabe_startstand_rot_loesung_gruen(tmp_path, projekt_cache, task_id):
    task = next(t for t in grossprojekt.load() if t["id"] == task_id)
    original = grossprojekt.original_files(projekt_cache)
    d = tmp_path / task_id
    start = grossprojekt.start_files(task, projekt_cache)
    if task["eingriff"]:
        assert start != original                       # Fehler steckt nur in der Kopie
    compare.write_project(d, start)
    py = compare.python_cmd()
    ok, detail, score = grossprojekt.grade_ex(task, d, py, ziel=projekt_cache)
    assert not ok and detail.startswith("FEHLER"), detail
    assert score < 1
    loesung_anwenden(d, task_id)
    ok, detail, score = grossprojekt.grade_ex(task, d, py, ziel=projekt_cache)
    assert ok, detail
    assert score == 1
    assert not any(p.name.startswith("_pruefung") for p in d.rglob("*"))       # Prüfung wieder entfernt
    assert grossprojekt.original_files(projekt_cache) == original              # Original unverändert
