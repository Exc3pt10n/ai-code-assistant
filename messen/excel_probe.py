"""Versuch: /excel mit einem echten Modell an einer Mappe mit bekannten Regeln."""
import argparse, os, sys, threading, time
from pathlib import Path
hier = Path(__file__).resolve().parent
sys.path[:0] = [str(hier.parent), str(hier.parent / "tests")]
from kern import backends  # noqa: E402
from kern.agent import Agent, clean_text  # noqa: E402
from kern.backends import make_backend  # noqa: E402
from kern.config import Settings, data_dir  # noqa: E402
from kern.project import Project  # noqa: E402
from test_excel import schreibe
from vbabau import projekt  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--modell", required=True)
ap.add_argument("--auftrag", required=True)
ap.add_argument("--zeit", type=float, default=4200)
a = ap.parse_args()
backends._post_stream.__defaults__ = (3600,)
P = {"A1": 12.5, "B2": 80.0, "C3": 199.9}
z = dict(zip(("A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1"), ("Artikel", "Kunde", "Menge", "Preis", "Rabatt", "Betrag", "Versand", "Freigabe")))
for i in range(2, 42):
    art, kunde, menge = list(P)[i % 3], "Stamm" if i % 4 < 2 else "Neu", float((i * 37) % 260 + 1)
    r = (0.08 if menge >= 200 else 0.05 if menge >= 100 else 0.0) + (0.02 if kunde == "Stamm" else 0.0)
    if i == 17:
        r = 0.25
    b = round(menge * P[art] * (1 - r) + 1e-9, 2)
    v = 0.0 if b >= 500 else 9.9
    z |= {f"A{i}": art, f"B{i}": kunde, f"C{i}": menge, f"D{i}": (f"VLOOKUP(A{i},Preise!$A$2:$B$4,2,FALSE)", P[art]),
          f"E{i}": 0.25 if i == 17 else (f'IF(C{i}>=Sätze!$B$4,Sätze!$B$5,IF(C{i}>=Sätze!$B$2,Sätze!$B$3,0))+IF(B{i}="Stamm",Sätze!$B$6,0)', r),
          f"F{i}": (f"ROUND(C{i}*D{i}*(1-E{i}),2)", b), f"G{i}": (f"IF(F{i}>=Sätze!$B$7,0,Sätze!$B$8)", v),
          f"H{i}": (f'IF(OR(F{i}>Sätze!$B$9,E{i}>0.1),"Leitung",IF(F{i}>1000,"Team","keine"))',
                    "Leitung" if b > 5000 or r > 0.1 else "Team" if b > 1000 else "keine")}
S = [("Satz", "Wert"), ("Rabatt ab Menge", 100.0), ("Rabatt", 0.05), ("Großer Rabatt ab Menge", 200.0), ("Großer Rabatt", 0.08),
     ("Stammkundenbonus", 0.02), ("Versandfrei ab", 500.0), ("Versandkosten", 9.9), ("Freigabe durch Leitung ab", 5000.0)]
s = {f"{c}{i}": w for i, t in enumerate(S, 1) for c, w in zip("AB", t)}
p = {"A1": "Artikel", "B1": "Preis"} | {f"{c}{i}": w for i, t in enumerate(P.items(), 2) for c, w in zip("AB", t)}
ordner = data_dir() / "projekt"
ordner.mkdir(parents=True)
MODUL = """Option Explicit
Const SP_BETRAG = 6

' Mahngebuehr fuer ueberfaellige Rechnungen
Public Function Mahngebuehr(ByVal betrag As Double, ByVal tage As Long) As Double
    If tage <= 14 Or betrag < 20 Then
        Mahngebuehr = 0
    ElseIf tage <= 30 Then
        Mahngebuehr = 5
    Else
        Mahngebuehr = 5 + WorksheetFunction.Round(betrag * 0.01, 2)
    End If
End Function

Sub AuftraegePruefen()
    Dim ws As Worksheet, i As Long
    Set ws = Worksheets("Angebote")
    For i = 2 To 41
        If ws.Cells(i, SP_BETRAG).Value > 10000 And ws.Range("B" & i).Value = "Neu" Then
            ws.Range("K" & i).Value = "Vorkasse"
        End If
    Next i
End Sub

Sub Drucken()
    ActiveSheet.PrintOut Copies:=2
End Sub
"""
BLATT = """Private Sub Worksheet_Change(ByVal Target As Range)
    If Target.Column = 3 And Target.Value > 5000 Then
        MsgBox "Mengen ueber 5000 nur nach Ruecksprache mit dem Lager"
        Target.Value = 5000
    End If
End Sub
"""
z |= {"I1": "Tage überfällig", "J1": "Mahngebühr", "K1": "Zahlart"}
for i in range(2, 42):
    t, b = float(i * 3 % 50), z[f"F{i}"][1]
    z |= {f"I{i}": t, f"J{i}": (f"Mahngebuehr(F{i},I{i})", 0.0 if t <= 14 or b < 20 else 5.0 if t <= 30 else round(5 + b * 0.01 + 1e-9, 2))}
schreibe(ordner / "angebote.xlsm", {"Angebote": z, "Sätze": s, "Preise": p}, blattende={"Angebote": '<sheetPr codeName="Tabelle1"/>'},
         mehr={"xl/vbaProject.bin": projekt({"Tabelle1": BLATT, "Modul1": MODUL}, ("Tabelle1",))})
st = Settings(data_dir() / "e.json")
st.values.update(model=a.modell, num_ctx=16384, ctx_auto=False, permission_mode="alles", work_mode="code", web_access="aus", task_branch=False)
proj = Project(str(ordner))
proj.refresh()


t0 = time.time()


def emit(e):
    if e.get("type") in ("step_start", "step_end", "notice"):
        print(f"{time.time() - t0:6.0f}", e["type"], str(e.get("label") or e.get("summary") or e.get("text"))[:400], flush=True)
    if e.get("type") == "permission":       # niemand da: Fragen zeigen und zulassen, sonst wartet der Lauf bis zum Ende
        print("   FRAGE", str(e)[:600], flush=True)
        ag.answer_permission(e["id"], "los" if e.get("kind") == "plan" else "ja")


ag = Agent(proj, make_backend(st), st, emit)
fertig = threading.Event()


def waechter():
    if not fertig.wait(a.zeit):
        ag.stop()


threading.Thread(target=waechter, daemon=True).start()
ag.run_turn(a.auftrag)
fertig.set()
print(f"DAUER {time.time() - t0:.0f} s")
for m in ag.full_log():
    print("=====", m["role"], m.get("name") or "")
    if m.get("tool_calls"):
        print(str(m["tool_calls"])[:3000])
    print(clean_text(str(m.get("content") or ""))[:6000])
for f in sorted(ordner.rglob("*.py")):
    print("##### ", f.name)
    print(f.read_text(encoding="utf-8"))
sys.stdout.flush()
os._exit(0)
