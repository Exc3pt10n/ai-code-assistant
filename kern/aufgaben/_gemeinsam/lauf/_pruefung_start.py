"""Prüfung für übersetzte und ausgeführte Sprachen: startet _pruefung_code.<endung>.txt gegen das Projekt des Modells.

Der Prüfcode gibt je Teilprüfung „OK name“ oder „FEHLER name“ aus. Eigene Tests des Modells laufen nicht mit, damit ein
fehlendes Testpaket die Bewertung nicht verfälscht."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
TMP = HIER / ".pruefung_tmp"
LIMIT = int(os.environ.get("AICA_PRUEFLIMIT", "110"))
CSPROJ = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
  <Nullable>disable</Nullable><RollForward>Major</RollForward></PropertyGroup>
  <ItemGroup><ProjectReference Include="../Shop.csproj" /></ItemGroup>
</Project>
"""


def lauf(cmd, cwd):
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", GOTOOLCHAIN="local", GOFLAGS="", GOWORK="off",
               NODE_NO_WARNINGS="1")
    exe = shutil.which(cmd[0])
    if not exe:
        print(f"FEHLER: {cmd[0]} ist nicht installiert")
        sys.exit(1)
    return subprocess.run([exe, *cmd[1:]], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=LIMIT, env=env)


def ausfuehren(art, code):
    if art == "java":
        (TMP / "Pruefung.java").write_text(code, encoding="utf-8")
        r = lauf(["javac", "-encoding", "UTF-8", "-sourcepath", str(HIER), "-d", str(TMP / "out"), str(TMP / "Pruefung.java")], HIER)
        if r.returncode:
            return r
        return lauf(["java", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-cp", str(TMP / "out"), "Pruefung"], HIER)
    if art == "go":
        for f in [HIER / "go.mod", *HIER.glob("*.go")]:
            if f.is_file() and not f.name.endswith("_test.go"):
                shutil.copy(f, TMP / f.name)
        (TMP / "zz_pruefung_test.go").write_text(code, encoding="utf-8")
        return lauf(["go", "test", "-vet=off", "-count=1", "-v", "-run", "^TestZZPruefung$", "."], TMP)
    if art == "cs":
        (TMP / "Pruefung.csproj").write_text(CSPROJ, encoding="utf-8")
        (TMP / "Pruefung.cs").write_text(code, encoding="utf-8")
        return lauf(["dotnet", "run", "--project", str(TMP / "Pruefung.csproj")], HIER)
    datei = TMP / f"pruefung.{art}"
    datei.write_text(code, encoding="utf-8")
    return lauf(["php" if art == "php" else "node", str(datei)], HIER)


def main():
    quelle = next(HIER.glob("_pruefung_code.*.txt"))
    code = quelle.read_text(encoding="utf-8")
    n = len(re.findall(r"^\s*P\(", code, re.M))
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir()
    try:
        r = ausfuehren(quelle.name.split(".")[1], code)
    except subprocess.TimeoutExpired:
        print(f"TEILPUNKTE: 0/{n}")
        print(f"FEHLER: Prüfung nach {LIMIT} s abgebrochen (Endlosschleife?)")
        sys.exit(1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    zeilen = [z.strip() for z in r.stdout.splitlines() if z.startswith(("OK ", "FEHLER "))]
    gut = sum(z.startswith("OK ") for z in zeilen)
    print(f"TEILPUNKTE: {min(gut, n)}/{n}")
    schlecht = [z for z in zeilen if z.startswith("FEHLER ")]
    if schlecht:
        print(("FEHLER: " + schlecht[0][7:])[:400])
        sys.exit(1)
    if gut < n:
        raus = [z.strip() for z in (r.stdout + "\n" + r.stderr).splitlines() if z.strip() and not z.startswith("Picked up")]
        grund = next((z for z in raus if re.search(r"error|panic|exception|\.go:\d+", z, re.I)), raus[-1] if raus else "?")
        print(("FEHLER: läuft nicht durch – " + grund)[:400])
        sys.exit(1)
    print(f"OK: {gut} Prüfungen bestanden")


main()
