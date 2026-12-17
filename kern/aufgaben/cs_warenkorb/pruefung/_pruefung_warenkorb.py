"""Prüfung „Warenkorb mit Gutschein“: kleines C#-Prüfprojekt, das Shop.csproj referenziert."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
ORDNER = HIER / ".pruefung_cs"

CHECKS = r'''
using Shop;
Console.OutputEncoding = System.Text.Encoding.UTF8;
void P(string name, Func<bool> f) {
    try { Console.WriteLine((f() ? "OK " : "FEHLER ") + name); }
    catch (Exception e) { Console.WriteLine("FEHLER " + name + ": " + e.GetType().Name + ": " + e.Message); }
}
bool Wirft<T>(Action a) where T : Exception { try { a(); } catch (T) { return true; } catch (Exception) { return false; } return false; }
Warenkorb Neu() { var w = new Warenkorb(); w.Hinzufuegen("Apfel", 2.50m, 4); w.Hinzufuegen("Brot", 3.20m, 1); return w; }

P("Menge 0 wirft ArgumentOutOfRangeException", () => { var w = Neu(); return Wirft<ArgumentOutOfRangeException>(() => w.Hinzufuegen("Milch", 1m, 0)) && w.Positionen.Count == 2; });
P("negativer Preis wirft, nichts geändert", () => { var w = Neu(); return Wirft<ArgumentOutOfRangeException>(() => w.Hinzufuegen("Apfel", -1m, 1)) && w.Positionen.Count == 2 && w.Positionen[0].Menge == 4; });
P("Preis 0 ist erlaubt", () => { var w = Neu(); w.Hinzufuegen("Probe", 0m, 1); return w.Positionen.Count == 3; });
P("gleicher Artikel erhöht Menge (Groß/Klein egal)", () => { var w = Neu(); w.Hinzufuegen("APFEL", 9m, 2); return w.Positionen.Count == 2 && w.Positionen[0].Menge == 6 && w.Positionen[0].Einzelpreis == 2.50m && w.Positionen[0].Artikel == "Apfel"; });
P("Entfernen", () => { var w = Neu(); return w.Entfernen("brot") && w.Positionen.Count == 1 && !w.Entfernen("Brot") && !w.Entfernen("Käse"); });
P("Gesamt ohne Rabatt und Gutschein", () => Neu().Gesamt(null) == 13.20m && Neu().Gesamt("") == 13.20m);
P("Gesamt mit SPAR10", () => Neu().Gesamt("spar10") == 3.20m);
P("nie unter 0", () => { var w = new Warenkorb(); w.Hinzufuegen("Kaugummi", 0.99m, 1); return w.Gesamt("SPAR10") == 0m; });
P("Rabatt ab genau 100", () => { var w = new Warenkorb(); w.Hinzufuegen("Jacke", 100m, 1); return w.Gesamt(null) == 95m; });
P("knapp unter 100 kein Rabatt", () => { var w = new Warenkorb(); w.Hinzufuegen("Jacke", 99.99m, 1); return w.Gesamt(null) == 99.99m; });
P("Rabatt, dann Gutschein, gerundet", () => { var w = new Warenkorb(); w.Hinzufuegen("Schuhe", 123.45m, 1); return w.Gesamt("SPAR10") == 107.28m; });
P("kaufmännisch gerundet", () => { var w = new Warenkorb(); w.Hinzufuegen("A", 100.30m, 1); return w.Gesamt(null) == 95.29m; });
P("unbekannter Gutschein wirft ArgumentException", () => Wirft<ArgumentException>(() => Neu().Gesamt("GRATIS")));
'''

PROJ = '''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
  <Nullable>disable</Nullable><RollForward>Major</RollForward><NoWarn>CS8321</NoWarn></PropertyGroup>
  <ItemGroup><ProjectReference Include="../Shop.csproj" /></ItemGroup>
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
        print("TEILPUNKTE: 0/13")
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
