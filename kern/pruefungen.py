"""Bleibende Prüfungen (Sprint 12, T1/T2).

Ein Projekt ohne Tests bekommt auf Wunsch eine eigene Prüfdatei im selben Format wie der Selbsttest:
pruefungen.py (Python, SQL), pruefungen.js, pruefungen.php, bei C# ein kleines Konsolenprojekt in .pruefungen/
(Ordner mit Punkt: dotnet nimmt ihn nicht in dein Projekt auf), bei ABAP die lokale Testklassen-Datei.
Die Datei braucht keine zusätzlichen Pakete (kein NuGet, kein Composer) und wird danach automatisch als Test erkannt.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import selbsttest, sprache

PERM = {"py": "pruefungen.py", "sql": "pruefungen.py", "js": "pruefungen.js", "php": "pruefungen.php",
        "cs": ".pruefungen/Pruefungen.cs"}
CS_PROJ = ".pruefungen/Pruefungen.csproj"
_HEAD_OLD = re.compile(r"Selbsttest – Gerüst von AI Code Assistant( für (\w+))? \(wird nach dem Auftrag gelöscht[^)]*\)\.?")
# Beginn des Abschlussblocks (Zusammenfassung + Rückgabewert) je Sprache
_END_START = re.compile(r"^(if _anzahl == 0:|if \(anzahl === 0\) \{|if \(anzahl == 0\)|"
                        r"if \(\$GLOBALS\['anzahl'\] === 0\) \{)\s*$", re.M)
_SRC_EXT = {"py": (".py",), "js": (".js", ".cjs"), "php": (".php",), "cs": (".cs",), "sql": (".sql",),
            "abap": (".clas.abap",)}


def existing(root: Path) -> list[str]:
    root = Path(root)
    out = [n for n in ("pruefungen.py", "pruefungen.js", "pruefungen.php") if (root / n).is_file()]
    if (root / CS_PROJ).is_file() and (root / PERM["cs"]).is_file():
        out.append(PERM["cs"])
    return out


def command(root: Path, python: str = "python") -> str | None:
    """Befehl, der alle bleibenden Prüfungen ausführt (None: keine da)."""
    cmds = []
    for rel in existing(root):
        if rel.endswith(".cs"):
            cmds.append(f'dotnet test "{CS_PROJ}"' if is_xunit(root) else f'dotnet run --project "{CS_PROJ}"')
        else:
            cmds.append(f'{ {"py": python, "js": "node", "php": "php"}[rel.rsplit(".", 1)[1]]} "{rel}"')
    return " && ".join(cmds) or None


def _permanent(text: str, run: str) -> str:
    def head(m):
        what = f" für {m.group(2)}" if m.group(2) else ""
        return sprache.t("Bleibende Prüfungen{0} – angelegt von AI Code Assistant. Ausführen: {1}", what, run)
    return _HEAD_OLD.sub(head, text, count=1)


def _run_hint(lang: str, rel: str) -> str:
    if lang == "abap":
        return "ABAP-Unit (Strg+Umsch+F10 in Eclipse/ADT)"
    if lang == "cs":
        return f"dotnet run --project {CS_PROJ}"
    return f'{ {"py": "python", "sql": "python", "js": "node", "php": "php"}[lang]} {rel}'


def _split(text: str, mark: str) -> tuple[str, str, str]:
    """(Kopf bis vor die Markierung, Prüfungen, Abschluss)."""
    if mark not in text:
        return text, "", ""
    head, rest = text.split(mark, 1)
    m = _END_START.search(rest)
    return head, (rest[:m.start()] if m else rest), (rest[m.start():] if m else "")


def merge(old: str, new: str, lang: str) -> str:
    """Neue Prüfungen aus einem Selbsttest an eine bestehende Prüfdatei anhängen (Kopfzeilen wie import/using
    ergänzen, Prüfungen vor den Abschluss)."""
    mark = selbsttest.MARK[lang]
    o_head, o_checks, o_end = _split(old, mark)
    n_head, n_checks, _ = _split(new, mark)
    if mark not in old or mark not in new:
        return old
    have = {l.strip() for l in old.splitlines() if l.strip()}
    add_head = [l for l in n_head.splitlines() if l.strip() and l.strip() not in have
                and re.match(r"\s*(import |from \S+ import |const \w+ = require\(|require_once |using [\w.]+;)", l)]
    usings = [l for l in add_head if l.strip().startswith("using ")]
    other = [l for l in add_head if l not in usings]
    checks = [l for l in n_checks.strip("\n").splitlines() if l.strip() not in have or not l.strip()]
    out = ("\n".join(usings) + "\n" if usings else "") + o_head
    if other:
        out = out.rstrip("\n") + "\n" + "\n".join(other) + "\n"
    out += mark + o_checks.rstrip("\n") + ("\n" + "\n".join(checks) if checks else "") + "\n" + o_end
    return out


def keep(root: Path, lang: str, rel: str, content: str, extra: dict[str, str] | None = None) -> list[str]:
    """T2: einen grünen Selbsttest als bleibende Prüfung ins Projekt übernehmen. Gibt die geschriebenen Dateien zurück."""
    root = Path(root)
    if lang == "abap":
        (root / rel).write_text(_permanent(content, _run_hint(lang, rel)), encoding="utf-8")
        return [rel]
    target = PERM.get(lang)
    if not target:
        raise ValueError(sprache.t("Für diese Sprache ({0}) gibt es noch keine bleibenden Prüfungen.", lang))
    path = root / target
    written = []
    if path.is_file():
        old = path.read_text(encoding="utf-8")
        path.write_text(merge(old, content, lang), encoding="utf-8")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_permanent(content, _run_hint(lang, target)), encoding="utf-8")
    written.append(target)
    if lang == "cs" and not (root / CS_PROJ).is_file():
        proj = next((v for k, v in (extra or {}).items() if k.endswith(".csproj")), None)
        if not proj:
            raise ValueError(sprache.t("Die Projektdatei des C#-Selbsttests fehlt – bitte „Bleibende Prüfungen anlegen“ nutzen."))
        (root / CS_PROJ).write_text(proj.replace("Selbsttest von AI Code Assistant, wird danach gelöscht",
                                                 "Bleibende Prüfungen von AI Code Assistant"), encoding="utf-8")
        written.append(CS_PROJ)
    return written


def _sources(root: Path, files: list[str], lang: str) -> list[str]:
    ext = _SRC_EXT[lang]
    out = []
    for f in files:
        name = f.rsplit("/", 1)[-1]
        low = f.lower()
        if not low.endswith(ext) or selbsttest.is_test_like(name) or "selbsttest" in low or "pruefungen" in low:
            continue
        if lang == "cs" and (low.startswith((".", "obj/", "bin/")) or "/obj/" in low or "/bin/" in low):
            continue
        out.append(f)
    return out[:12]


def language(files: list[str]) -> str | None:
    """Hauptsprache eines Projekts ohne Tests – die mit den meisten Quelldateien."""
    count = {}
    for lang, ext in _SRC_EXT.items():
        count[lang] = sum(1 for f in files if f.lower().endswith(ext))
    best = max(count, key=lambda k: count[k])
    return best if count[best] else None


def create(root: Path, files: list[str], lang: str | None = None) -> dict:
    """T1: Prüfdatei anlegen (noch ohne Prüfungen). Gibt {lang, files, task} zurück; task ist der Auftrag ans Modell."""
    root = Path(root)
    lang = lang or language(files)
    if not lang:
        raise ValueError(sprache.t("Keine Quelldateien gefunden, für die AI Code Assistant Prüfungen anlegen kann."))
    src = _sources(root, files, lang)
    if lang == "abap":
        written = []
        for f in src:
            t = selbsttest.abap_target(root, [f])
            if t:
                (root / t[1]).write_text(_permanent(selbsttest.abap_frame(t[0]), _run_hint("abap", t[1])),
                                         encoding="utf-8")
                written.append(t[1])
        if not written:
            raise ValueError(sprache.t("Alle ABAP-Klassen haben schon Testklassen."))
        return {"lang": lang, "files": written, "task": (
            sprache.t("Schreibe ABAP-Unit-Tests in {0}: eine Testmethode je Regel, mit "
              "cl_abap_unit_assert=>assert_equals und konkreten Beispielen, auch Grenzfällen. Ändere den "
              "Programmcode nicht, nur die Testklassen. Führe die Tests danach aus.", ', '.join(written)))}
    if lang in ("py", "js") and any("/" in f for f in src):
        src = [f for f in src if "/" not in f] or src        # Gerüst lädt nur Module im Projektordner direkt
    target = PERM[lang]
    if (root / target).exists():
        raise ValueError(sprache.t("{0} gibt es schon – neue Prüfungen kommen dort hinein.", target))
    sc = selbsttest.scaffold(lang, root, src)
    if not sc:
        raise ValueError(sprache.t("Für dieses Projekt kann AI Code Assistant noch keine Prüfdatei anlegen "
                         "(bei C# braucht es eine SDK-Projektdatei)."))
    _, text, _note = sc
    path = root / target
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_permanent(text, _run_hint(lang, target)), encoding="utf-8")
    written = [target]
    if lang == "cs":
        for rel, extra in selbsttest.extra_files("cs", root, src).items():
            (root / CS_PROJ).write_text(extra.replace("Selbsttest von AI Code Assistant, wird danach gelöscht",
                                                      "Bleibende Prüfungen von AI Code Assistant"), encoding="utf-8")
            written.append(CS_PROJ)
            break
    names = ", ".join(src) if src else sprache.t("die wichtigsten Dateien")
    return {"lang": lang, "files": written, "task": (
        sprache.t("In {0} liegt jetzt ein Gerüst für bleibende Prüfungen (Hilfsfunktion pruefe). Schreibe an "
          "der Markierung „{1}“ Prüfungen für das wichtigste Verhalten von {2}: konkrete Beispiele "
          "mit erwarteten Ergebnissen, auch Grenzfälle und Fehlerfälle. Ändere den Programmcode "
          "nicht. Führe die Prüfungen danach mit `{3}` aus. Schlägt eine Prüfung fehl, sag mir, ob "
          "der Fehler im Programm oder in der Prüfung liegt, statt das Programm zu ändern.", target, selbsttest.MARK[lang], names, _run_hint(lang, target)))}


# ---------------------------------------------------------------- X1: ins Standardformat umwandeln (Sprint 13)
XUNIT_PACKAGES = (("Microsoft.NET.Test.Sdk", "17.11.1"), ("xunit", "2.9.2"), ("xunit.runner.visualstudio", "2.8.2"))


def is_xunit(root: Path) -> bool:
    p = Path(root) / CS_PROJ
    try:
        return "xunit" in p.read_text(encoding="utf-8").lower()
    except OSError:
        return False


def to_xunit(root: Path) -> list[str]:
    """Bleibende C#-Prüfungen in ein xUnit-Testprojekt umwandeln: eine Testzeile je Regel (Theory über die Regeln).
    Der Prüfcode bleibt Wort für Wort erhalten; er läuft einmal, xUnit zeigt jede Regel einzeln."""
    root = Path(root)
    cs, proj = root / PERM["cs"], root / CS_PROJ
    if not cs.is_file() or not proj.is_file():
        raise ValueError(sprache.t("Es gibt noch keine bleibenden C#-Prüfungen (.pruefungen)."))
    if is_xunit(root):
        raise ValueError(sprache.t("Die Prüfungen sind schon ein xUnit-Projekt."))
    text, ptext = cs.read_text(encoding="utf-8-sig"), proj.read_text(encoding="utf-8-sig")
    mark = selbsttest.MARK["cs"]
    head, checks, _end = _split(text, mark)
    if mark not in text:
        raise ValueError(sprache.t("Die Prüfdatei hat ihre Markierung verloren – automatisch umwandeln geht nicht."))
    ref = re.search(r'<ProjectReference\s+Include="([^"]+)"', ptext)
    fw = re.search(r"<TargetFrameworks?>([^<;]+)", ptext)
    if not ref or not fw:
        raise ValueError("In .pruefungen/Pruefungen.csproj fehlen Projektverweis oder Zielframework.")
    usings = sorted({l.strip() for l in head.splitlines() if re.match(r"\s*using\s+[\w.]+\s*;", l)}
                    | {"using System;", "using System.Collections.Generic;", "using System.Linq;", "using Xunit;"})
    body = "\n".join(("        " + l) if l.strip() else "" for l in checks.strip("\n").splitlines())
    cs.write_text("// Bleibende Prüfungen als xUnit-Tests – angelegt von AI Code Assistant. Ausführen: dotnet test "
                  f"{CS_PROJ}\n" + "\n".join(usings) + _XUNIT_CLASS.replace("{checks}", body), encoding="utf-8")
    pkgs = "".join(f'    <PackageReference Include="{n}" Version="{v}" />\n' for n, v in XUNIT_PACKAGES)
    proj.write_text('<Project Sdk="Microsoft.NET.Sdk">\n  <!-- Bleibende Prüfungen von AI Code Assistant (xUnit) -->\n'
                    f"  <PropertyGroup>\n    <TargetFramework>{fw.group(1).strip()}</TargetFramework>\n"
                    "    <ImplicitUsings>enable</ImplicitUsings>\n    <Nullable>disable</Nullable>\n"
                    "    <IsPackable>false</IsPackable>\n    <IsTestProject>true</IsTestProject>\n"
                    "    <NoWarn>$(NoWarn);CS8321;CS0168</NoWarn>\n  </PropertyGroup>\n"
                    f"  <ItemGroup>\n{pkgs}  </ItemGroup>\n"
                    f'  <ItemGroup>\n    <ProjectReference Include="{ref.group(1)}" />\n  </ItemGroup>\n</Project>\n',
                    encoding="utf-8")
    return [PERM["cs"], CS_PROJ]


_XUNIT_CLASS = """

public class Pruefungen
{
    // Alle Prüfungen laufen einmal; xUnit zeigt danach jede Regel als eigenen Test.
    static readonly List<(string Regel, bool Ok, string Info)> Ergebnisse = Ausfuehren();

    public static IEnumerable<object[]> Regeln() => Ergebnisse.Select(e => new object[] { e.Regel });

    [Theory]
    [MemberData(nameof(Regeln))]
    public void Regel(string regel)
    {
        var e = Ergebnisse.First(x => x.Regel == regel);
        Assert.True(e.Ok, e.Regel + (e.Info != "" ? " – " + e.Info : ""));
    }

    static List<(string Regel, bool Ok, string Info)> Ausfuehren()
    {
        var _aicaListe = new List<(string Regel, bool Ok, string Info)>();

        void pruefe(string regel, Func<bool> pruefung, string info = "")
        {
            bool ok;
            try { ok = pruefung(); }
            catch (Exception e) { ok = false; info = e.GetType().Name + ": " + e.Message; }
            var name = regel;
            for (int i = 2; _aicaListe.Any(x => x.Regel == name); i++) name = regel + " (" + i + ")";
            _aicaListe.Add((name, ok, info));
        }

        bool wirft<T>(Action funktion) where T : Exception
        {
            try { funktion(); }
            catch (T) { return true; }
            catch (Exception) { return false; }
            return false;
        }

        bool gleich<T>(IEnumerable<T> a, IEnumerable<T> b) => a.SequenceEqual(b);

{checks}

        if (_aicaListe.Count == 0) _aicaListe.Add(("noch keine Prüfungen", false, "ergänze pruefe(...)"));
        return _aicaListe;
    }
}
"""
