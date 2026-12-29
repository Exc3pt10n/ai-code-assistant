; Installationsprogramm für Windows (Inno Setup 6).
; Gebaut von installer/build.ps1; die Version kommt als /DAppVersion=… dazu.
; Installiert nur für den aktuellen Benutzer – keine Administratorrechte nötig.

#define AppName "AI Code Assistant"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppExe "python\AI Code Assistant.exe"

[Setup]
AppId={{441FB2E4-16F6-427F-AAEB-A2D0D073EB25}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Sebastian Jansen
AppCopyright=Copyright (c) 2026 Sebastian Jansen.
LicenseFile=..\LICENSE
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
; Ältere Fassungen haben sich gemerkt, beim Deinstallieren den ganzen Ordner zu löschen – diesen Eintrag ersetzen
UninstallLogMode=overwrite
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=AI-Code-Assistant-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\app.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=yes
RestartApplications=no

[Languages]
; Deutsches Windows: Deutsch, sonst die erste Sprache (Englisch)
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
english.OrdnerBelegt=This folder already contains other files. Please choose an empty or new folder.
german.OrdnerBelegt=In diesem Ordner liegen schon andere Dateien. Bitte einen leeren oder neuen Ordner angeben.

english.NochOffen=AI Code Assistant is still running, so it was not changed. Please close all of its windows and try again.
german.NochOffen=AI Code Assistant läuft noch und wurde deshalb nicht geändert. Bitte schließe alle Fenster der App und versuche es noch einmal.

english.OrdnerOffen=Other users of this computer can change files in this folder, and Setup could not restrict that. They could run their own code with your rights this way. Install here anyway?
german.OrdnerOffen=In diesem Ordner können andere Benutzer dieses Rechners Dateien ändern, und das ließ sich nicht einschränken. Sie könnten so eigenen Code mit deinen Rechten ausführen. Trotzdem hier installieren?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "-m kern"; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "-m kern"; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "-m kern"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; auch Dateien, die später durch Auto-Updates dazukamen – aber nie etwas, das nicht zum Programm gehört
Type: filesandordirs; Name: "{app}\kern"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\kern.alt"
Type: filesandordirs; Name: "{app}\python.alt"
Type: filesandordirs; Name: "{app}\.kern-update"
Type: files; Name: "{app}\requirements.txt"
Type: files; Name: "{app}\start.sh"
Type: files; Name: "{app}\AI Code Assistant starten.bat"
Type: dirifempty; Name: "{app}"

[Code]
{ Die alte Fassung wird vor der Installation nur zur Seite gelegt (kern.alt, python.alt). Klappt etwas nicht oder bricht
  jemand ab, kommt sie zurück. Einstellungen und Chats liegen woanders und bleiben immer unberührt.
  Aus der App heraus kommen zwei Angaben dazu: /WARTEN=<Prozess> (erst weiter, wenn er beendet ist) und /NEUSTART=1
  (App danach starten, auch nach einem Fehler). }
var
  Beiseite, Fertig: Boolean;

function OpenProcess(Zugriff: LongWord; Erben: LongBool; Prozess: LongWord): LongWord; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Griff: LongWord; Millisekunden: LongWord): LongWord; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Griff: LongWord): LongBool; external 'CloseHandle@kernel32.dll stdcall';

function AppBeendet: Boolean;
var
  Griff: LongWord;
begin
  Result := True;
  Griff := OpenProcess($00100000, False, StrToIntDef(ExpandConstant('{param:WARTEN|0}'), 0));
  if Griff <> 0 then
  begin
    Result := WaitForSingleObject(Griff, 60000) = 0;
    CloseHandle(Griff);
  end;
end;

{ Ein Ordner lässt sich nur umbenennen, wenn kein Programm mehr daraus läuft. Virenscanner halten Dateien manchmal kurz fest. }
function Umbenennen(Von, Nach: String): Boolean;
var
  I: Integer;
begin
  Result := not DirExists(Von);
  for I := 1 to 20 do
  begin
    if Result then
      Exit;
    Result := RenameFile(Von, Nach);
    if not Result then
      Sleep(500);
  end;
end;

procedure Zurueckholen(Ordner: String);
begin
  if DirExists(Ordner + '.alt') then
  begin
    DelTree(Ordner, True, True, True);
    if not Umbenennen(Ordner + '.alt', Ordner) then
      Log('Nicht zurückgeholt: ' + Ordner);
  end;
end;

procedure AltesZurueckholen;
begin
  Zurueckholen(ExpandConstant('{app}\python'));
  Zurueckholen(ExpandConstant('{app}\kern'));
end;

procedure Wegwerfen(Ordner: String);
begin
  { erst umbenennen: Ein Ordner .alt steht immer für eine Installation, die nicht fertig wurde }
  if Umbenennen(Ordner + '.alt', Ordner + '.weg') then
    DelTree(Ordner + '.weg', True, True, True);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  App: String;
begin
  App := ExpandConstant('{app}');
  if CurStep = ssInstall then
  begin
    AltesZurueckholen;                    { Rest einer Installation, die der Rechner mittendrin beendet hat }
    DelTree(App + '\python.weg', True, True, True);
    DelTree(App + '\kern.weg', True, True, True);
    Beiseite := True;
    if not Umbenennen(App + '\python', App + '\python.alt') or not Umbenennen(App + '\kern', App + '\kern.alt') then
    begin
      SuppressibleMsgBox(CustomMessage('NochOffen'), mbError, MB_OK, IDOK);
      Abort;
    end;
  end;
  if CurStep = ssPostInstall then
  begin
    Fertig := True;
    Wegwerfen(App + '\python');
    Wegwerfen(App + '\kern');
  end;
end;

procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if Beiseite and not Fertig then
    AltesZurueckholen;
  if ExpandConstant('{param:NEUSTART|0}') = '1' then
    Exec(ExpandConstant('{param:DIR}\{#AppExe}'), '-m kern', ExpandConstant('{param:DIR}'), SW_SHOWNORMAL, ewNoWait, Code);
end;

{ Erlaubt: neuer oder leerer Ordner, eine vorhandene Installation und jeder Ordner mit dem Namen des Programms }
function OrdnerPasst(Ordner: String): Boolean;
var
  Fund: TFindRec;
begin
  Result := True;
  if CompareText(ExtractFileName(RemoveBackslashUnlessRoot(Ordner)), '{#AppName}') = 0 then
    Exit;
  Ordner := AddBackslash(Ordner);
  { .alt: eine Installation, die der Rechner mittendrin beendet hat }
  if (FileExists(Ordner + 'kern\__init__.py') or FileExists(Ordner + 'kern.alt\__init__.py'))
    and (FileExists(Ordner + 'python\python.exe') or FileExists(Ordner + 'python.alt\python.exe')) then
    Exit;
  if FindFirst(Ordner + '*', Fund) then
  begin
    repeat
      if (Fund.Name <> '.') and (Fund.Name <> '..') then
        Result := False;
    until not FindNext(Fund);
    FindClose(Fund);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not OrdnerPasst(WizardDirValue) then
  begin
    SuppressibleMsgBox(CustomMessage('OrdnerBelegt'), mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function Icacls(Angaben: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{sys}\icacls.exe'), '"' + RemoveBackslashUnlessRoot(ExpandConstant('{app}')) + '" ' + Angaben,
    '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ Außerhalb des eigenen Benutzerordners (C:\Tools, D:\...) dürfen oft alle angemeldeten Benutzer schreiben. Dann könnte ein
  anderer Benutzer dem Programm Code unterschieben. Erst bekommt der eigene Benutzer den vollen Zugriff, dann behalten die
  anderen nur Lesen. S-1-1-0: Jeder, S-1-5-11: angemeldete Benutzer, S-1-5-32-545: Benutzer }
function OrdnerSchuetzen: Boolean;
begin
  Result := True;
  if Pos(Lowercase(AddBackslash(ExpandConstant('{%USERPROFILE}'))), Lowercase(ExpandConstant('{app}'))) = 1 then
    Exit;
  Result := ForceDirectories(ExpandConstant('{app}'))
    and Icacls('/grant "' + ExpandConstant('{%USERDOMAIN}') + '\' + ExpandConstant('{%USERNAME}') + '":(OI)(CI)F')
    and Icacls('/inheritance:d')
    { auch „Benutzer“ erst ganz entfernen: /grant:r ließe Rechte aus dem Laufwerk stehen, die nur für Unterordner gelten }
    and Icacls('/remove:g *S-1-1-0 *S-1-5-11 *S-1-5-32-545')
    and Icacls('/grant *S-1-5-32-545:(OI)(CI)RX');
end;

{ Bei einer Installation ohne Fenster (/VERYSILENT /DIR=...) gilt dasselbe }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not AppBeendet then
    Result := CustomMessage('NochOffen')
  else if not OrdnerPasst(ExpandConstant('{app}')) then
    Result := CustomMessage('OrdnerBelegt')
  else if not OrdnerSchuetzen and
    (SuppressibleMsgBox(CustomMessage('OrdnerOffen'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES) then
    Result := CustomMessage('OrdnerOffen');
end;
