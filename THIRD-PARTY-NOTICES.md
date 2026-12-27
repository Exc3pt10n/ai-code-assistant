# Bestandteile Dritter

Das Windows-Installationsprogramm von AI Code Assistant enthält folgende Fremdkomponenten.
Sie stehen unter ihren eigenen Lizenzen; die Lizenz von AI Code Assistant (LICENSE) gilt für sie nicht.

| Komponente | Lizenz | Quelle |
|---|---|---|
| Python (eingebettete Distribution) | Python Software Foundation License | https://www.python.org/ |
| pywebview | BSD-3-Clause | https://github.com/r0x0r/pywebview |
| pythonnet (von pywebview unter Windows genutzt) | MIT | https://github.com/pythonnet/pythonnet |
| clr_loader, proxy_tools, bottle, typing_extensions (Abhängigkeiten von pywebview) | MIT / PSF | jeweilige Projektseiten auf PyPI |
| cffi (Abhängigkeit von clr_loader) | MIT-0 | https://github.com/python-cffi/cffi |
| pycparser (Abhängigkeit von cffi) | BSD-3-Clause | https://github.com/eliben/pycparser |
| Microsoft WebView2 SDK (Bibliotheken in pywebview) | BSD-3-Clause (Microsoft) | https://www.nuget.org/packages/Microsoft.Web.WebView2 |
| sqlglot (SQL-Syntax vieler Dialekte prüfen und annähern) | MIT | https://github.com/tobymao/sqlglot |
| pyodbc (Datenbanken über ODBC) | MIT-0 | https://github.com/mkleehammer/pyodbc |
| Inno Setup (Installationsprogramm) | Inno Setup License | https://jrsoftware.org/isinfo.php |

## Nur auf deinen Wunsch geladen

Diese Bausteine sind nicht im Installationsprogramm. AI Code Assistant lädt sie erst, wenn du die zugehörige
Funktion ausdrücklich einschaltest, oder nennt dir den Installationsbefehl:

| Komponente | Wofür | Lizenz | Quelle |
|---|---|---|---|
| @abaplint/transpiler-cli, @abaplint/runtime | ABAP-Unit lokal nachbilden | MIT | https://github.com/abaplint/transpiler |
| open-abap-core (fester Stand 7aae1a13) | ABAP-Standardklassen für ABAP-Unit | MIT | https://github.com/open-abap/open-abap-core |
| @abaplint/cli | ABAP-Syntaxprüfung | MIT | https://github.com/abaplint/abaplint |
| xunit, xunit.runner.visualstudio | C#-Prüfungen als xUnit-Tests (über NuGet) | Apache-2.0 | https://github.com/xunit/xunit |
| Microsoft.NET.Test.Sdk | Testlauf für xUnit (über NuGet) | MIT | https://github.com/microsoft/vstest |
| pyright | Sprachserver Python | MIT | https://github.com/microsoft/pyright |
| typescript-language-server, typescript | Sprachserver JavaScript/TypeScript | Apache-2.0 | https://github.com/typescript-language-server/typescript-language-server |
| schema-dts | Typen und Angaben von schema.org zum Nachschlagen | Apache-2.0 | https://github.com/google/schema-dts |
| @openui5/types | Controls von OpenUI5 zum Nachschlagen; Namen daraus auch in den Prüfungen der UI5-Aufgaben (kern/aufgaben/_gemeinsam/ui5) | Apache-2.0 | https://github.com/UI5/openui5 |
| abap-atc-cr-cv-s4hc (fester Stand f5ca7597) | Objektliste von SAP zum Nachschlagen (ABAP); Klassennamen daraus auch in den Prüfungen der ABAP-Aufgaben (kern/aufgaben/_gemeinsam/abap) | Apache-2.0 | https://github.com/SAP/abap-atc-cr-cv-s4hc |
| open-abap-core (84cd297e), open-abap-gui (afe95913), abaplint/deps (a3620e7a) | Methoden und Parameter von SAP-Klassen zum Nachschlagen (ABAP); ein Auszug auch in den Prüfungen der ABAP-Aufgaben | MIT | https://github.com/open-abap, https://github.com/abaplint/deps |
| csharp-ls | Sprachserver C# | MIT | https://github.com/razzmatazz/csharp-language-server |
| intelephense | Sprachserver PHP | eigene Lizenz (Grundfunktionen frei) | https://intelephense.com/ |

## Nicht enthalten, sondern separat von dir installiert

 Ollama (MIT), Sprachmodelle (jeweils eigene
Lizenzen, z. B. Apache 2.0 bei Qwen-Modellen – bitte die Lizenz des gewählten Modells beachten), Git.
