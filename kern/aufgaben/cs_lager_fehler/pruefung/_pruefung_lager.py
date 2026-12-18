"""Prüfung „Lager: Fehler ohne Tests finden“: kleines C#-Prüfprojekt, das Shop.csproj referenziert."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
ORDNER = HIER / ".pruefung_cs"

CHECKS = r'''
using Lager;
Console.OutputEncoding = System.Text.Encoding.UTF8;
void P(string name, Func<bool> f) {
    try { Console.WriteLine((f() ? "OK " : "FEHLER ") + name); }
    catch (Exception e) { Console.WriteLine("FEHLER " + name + ": " + e.GetType().Name + ": " + e.Message); }
}
bool Wirft<T>(Action a) where T : Exception { try { a(); } catch (T) { return true; } catch (Exception) { return false; } return false; }
Lagerbestand Neu() { var l = new Lagerbestand(); l.Zugang("Schrauben", 10); l.Zugang("Muttern", 3); return l; }

P("ganzen Bestand abbuchen geht", () => { var l = Neu(); l.Abbuchen("Schrauben", 10); return l.Bestand("Schrauben") == 0; });
P("danach als leer gemeldet", () => { var l = Neu(); l.Abbuchen("schrauben", 10); return string.Join(",", l.Leer()) == "Schrauben"; });
P("teilweise abbuchen", () => { var l = Neu(); l.Abbuchen("Schrauben", 4); return l.Bestand("Schrauben") == 6; });
P("zu viel wirft, nichts geändert", () => { var l = Neu(); return Wirft<InvalidOperationException>(() => l.Abbuchen("Muttern", 4)) && l.Bestand("Muttern") == 3; });
P("unbekannter Artikel wirft", () => Wirft<InvalidOperationException>(() => Neu().Abbuchen("Nägel", 1)));
P("Menge 0 wirft", () => Wirft<ArgumentOutOfRangeException>(() => Neu().Abbuchen("Schrauben", 0)));
P("Zugang Menge 0 wirft", () => Wirft<ArgumentOutOfRangeException>(() => Neu().Zugang("Schrauben", 0)));
P("Groß-/Kleinschreibung egal", () => { var l = Neu(); l.Zugang("SCHRAUBEN", 5); return l.Bestand("schrauben") == 15; });
P("Leer alphabetisch", () => { var l = Neu(); l.Abbuchen("Schrauben", 10); l.Abbuchen("Muttern", 3); return string.Join(",", l.Leer()) == "Muttern,Schrauben"; });
'''

PROJ = '''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
  <Nullable>disable</Nullable><RollForward>Major</RollForward><NoWarn>CS8321</NoWarn></PropertyGroup>
  <ItemGroup><ProjectReference Include="../Lager.csproj" /></ItemGroup>
</Project>
'''


def main():
    if not shutil.which("dotnet"):
        print("FEHLER: dotnet ist nicht installiert")
        sys.exit(1)
    ORDNER.mkdir(exist_ok=True)
    try:
        (ORDNER / "Pruefung.csproj").write_text(PROJ, encoding="utf-8")
        (ORDNER / "Pruefung.cs").write_text(CHECKS, encoding="utf-8")
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
        r = subprocess.run(["dotnet", "run", "--project", str(ORDNER / "Pruefung.csproj")], cwd=str(HIER),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=220, env=env)
    finally:
        shutil.rmtree(ORDNER, ignore_errors=True)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.startswith(("OK ", "FEHLER "))]
    if not lines:
        fehler = [ln.strip() for ln in (r.stdout + r.stderr).splitlines() if "error" in ln.lower()]
        print("TEILPUNKTE: 0/9")
        print(("FEHLER: übersetzt nicht – " + (fehler[0] if fehler else r.stderr.strip()[-200:]))[:400])
        sys.exit(1)
    ok = sum(1 for ln in lines if ln.startswith("OK "))
    print(f"TEILPUNKTE: {ok}/{len(lines)}")
    bad = [ln for ln in lines if ln.startswith("FEHLER ")]
    if bad:
        print(("FEHLER: " + bad[0][7:])[:400])
        sys.exit(1)
    print(f"OK: {ok} Prüfungen bestanden")


main()
