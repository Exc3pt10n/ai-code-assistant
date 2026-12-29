# Bestandteile Dritter

Das Windows-Installationsprogramm von AI Code Assistant enthält folgende Fremdkomponenten.
Sie stehen unter ihren eigenen Lizenzen; die Lizenz von AI Code Assistant (LICENSE und kern/lizenzen/AICA.md) gilt für sie nicht.

| Komponente | Lizenz | Quelle |
|---|---|---|
| Python (eingebettete Distribution) | Python Software Foundation License | https://www.python.org/ |
| pywebview | BSD-3-Clause | https://github.com/r0x0r/pywebview |
| pythonnet (von pywebview unter Windows genutzt) | MIT | https://github.com/pythonnet/pythonnet |
| clr_loader, bottle, typing_extensions (Abhängigkeiten von pywebview) | MIT / PSF | jeweilige Projektseiten auf PyPI |
| proxy_tools (Abhängigkeit von pywebview, Code aus Werkzeug, Copyright (c) 2013 Armin Ronacher) | BSD-3-Clause, Text unten (auf PyPI als MIT angegeben) | https://github.com/jtushman/proxy_tools |
| cffi (Abhängigkeit von clr_loader) | MIT-0 | https://github.com/python-cffi/cffi |
| pycparser (Abhängigkeit von cffi) | BSD-3-Clause | https://github.com/eliben/pycparser |
| Microsoft WebView2 SDK (Bibliotheken in pywebview) | BSD-3-Clause (Microsoft) | https://www.nuget.org/packages/Microsoft.Web.WebView2 |
| sqlglot (SQL-Syntax vieler Dialekte prüfen und annähern) | MIT | https://github.com/tobymao/sqlglot |
| mdn-data (Namen der CSS-Eigenschaften im Web-Plugin) | CC0-1.0 | https://github.com/mdn/data |
| pyodbc (Datenbanken über ODBC) | MIT-0 | https://github.com/mkleehammer/pyodbc |
| Microsoft Visual C++ Runtime (in Python und pyodbc) | Lizenzbedingungen von Microsoft, Weitergabe als Laufzeitbibliothek | https://visualstudio.microsoft.com/license-terms/ |
| Inno Setup (Installationsprogramm) | Inno Setup License | https://jrsoftware.org/isinfo.php |

### Lizenztext zu proxy_tools (BSD-3-Clause)

Copyright (c) 2013 by Armin Ronacher (adapted by Jonathan Tushman 2014). All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
following conditions are met:

* Redistributions of source code must retain the above copyright notice, this list of conditions and the following
  disclaimer.
* Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following
  disclaimer in the documentation and/or other materials provided with the distribution.
* The names of the contributors may not be used to endorse or promote products derived from this software without
  specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES,
INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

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
| WordPress Playground (@wp-playground/cli 3.1.73) | PHP und SQLite für den Prüflauf in WordPress, nur im Linux zum Testen | GPL-2.0-or-later | https://github.com/WordPress/wordpress-playground |
| WordPress, Plugin Check | Prüflauf in WordPress, nur im Linux zum Testen | GPL-2.0-or-later | https://wordpress.org, https://github.com/WordPress/plugin-check |
| WP-CLI | Prüflauf in WordPress, nur im Linux zum Testen | MIT | https://github.com/wp-cli/wp-cli |
| Node.js | „Werkzeuge einrichten“ | MIT, mit weiteren Bestandteilen | https://github.com/nodejs/node |
| Python (Paket von NuGet) | „Werkzeuge einrichten“ | Python Software Foundation License | https://www.python.org/ |
| PHP | „Werkzeuge einrichten“ | je nach Fassung PHP License 3.01 oder BSD-3-Clause | https://github.com/php/php-src |
| .NET SDK | „Werkzeuge einrichten“ | MIT, einzelne Teile unter Microsoft-Bedingungen | https://github.com/dotnet/sdk |
| Git für Windows | „Werkzeuge einrichten“ | GPL-2.0 | https://github.com/git-for-windows/git |
| Quelltext von WordPress und verwendeten Plugins | Nachschlagen von Funktionen und Hooks | GPL-2.0-or-later, Plugins jeweils eigene Lizenz | https://wordpress.org |
| Abbilder von Python und Node (Debian), pytest | Linux zum Testen | jeweils eigene Lizenzen der Bestandteile, pytest MIT | https://hub.docker.com, https://github.com/pytest-dev/pytest |
| iobroker.js-controller, iobroker.admin | Prüflauf in ioBroker, nur im Linux zum Testen | MIT | https://github.com/ioBroker |
| @iobroker/repochecker | Prüfung von ioBroker-Adaptern auf Wunsch | MIT | https://github.com/ioBroker/ioBroker.repochecker |
| Pygments 2.21.0 | Modellvergleich „Großes Projekt“ | BSD-2-Clause | https://github.com/pygments/pygments |
| intelephense | Sprachserver PHP | eigene Lizenz (Grundfunktionen frei) | https://intelephense.com/ |

## Nur beim Bauen und Prüfen (GitHub Actions)

Diese Bausteine werden auf den Rechnern von GitHub Actions geladen. Sie landen nicht auf dem Rechner der Nutzer.
Die vollständige Liste mit Fassung, Fundstelle und Quelle führt die App in `kern/bausteine.json`; ein Test prüft,
dass jede feste Fassung im Code dort steht und keiner der mitgelieferten Bausteine unter GPL oder LGPL steht.

| Komponente | Wofür | Lizenz | Quelle |
|---|---|---|---|
| uv | Sperrlisten (`installer/*.lock`) mit Prüfsummen neu erzeugen | MIT oder Apache-2.0 | https://github.com/astral-sh/uv |
| rcedit | Name, Symbol und Fassung der Programmdatei setzen | MIT | https://github.com/electron/rcedit |
| GitHub Actions (checkout, setup-python, setup-node, setup-dotnet, setup-php, cache, upload-artifact, download-artifact) | Bau- und Testläufe | MIT | https://github.com/actions, https://github.com/shivammathur/setup-php |
| @abaplint/cli, @abaplint/transpiler-cli, @abaplint/runtime | Syntaxprüfung und ABAP-Unit in den Testläufen | MIT | https://github.com/abaplint |
| intelephense, pyright, typescript, typescript-language-server | Sprachserver-Tests in den Testläufen | eigene Lizenz (Grundfunktionen frei) / MIT / Apache-2.0 | siehe oben |
| .NET SDK, PHP | Selbsttests für C# und PHP in den Testläufen | MIT / PHP License 3.01 | https://github.com/dotnet/sdk, https://github.com/php/php-src |

## Nicht enthalten, sondern separat von dir installiert

Ollama (MIT), Sprachmodelle (jeweils eigene
Lizenzen, z. B. Apache 2.0 bei Qwen-Modellen – bitte die Lizenz des gewählten Modells beachten), Git.
