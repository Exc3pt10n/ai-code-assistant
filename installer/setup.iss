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

english.OrdnerOffen=Other users of this computer can change files in this folder, and Setup could not restrict that. They could run their own code with your rights this way. Install here anyway?
german.OrdnerOffen=In diesem Ordner können andere Benutzer dieses Rechners Dateien ändern, und das ließ sich nicht einschränken. Sie könnten so eigenen Code mit deinen Rechten ausführen. Trotzdem hier installieren?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; alten Programmstand vollständig ersetzen (Einstellungen liegen woanders und bleiben)
Type: filesandordirs; Name: "{app}\kern"
; auch Python: sonst blieben Teile der alten Fassung und fremde Dateien darin liegen
Type: filesandordirs; Name: "{app}\python"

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
Type: filesandordirs; Name: "{app}\.kern-update"
Type: files; Name: "{app}\requirements.txt"
Type: files; Name: "{app}\start.sh"
Type: files; Name: "{app}\AI Code Assistant starten.bat"
Type: dirifempty; Name: "{app}"

[Code]
{ Erlaubt: neuer oder leerer Ordner, eine vorhandene Installation und jeder Ordner mit dem Namen des Programms }
function OrdnerPasst(Ordner: String): Boolean;
var
  Fund: TFindRec;
begin
  Result := True;
  if CompareText(ExtractFileName(RemoveBackslashUnlessRoot(Ordner)), '{#AppName}') = 0 then
    Exit;
  Ordner := AddBackslash(Ordner);
  if FileExists(Ordner + 'kern\__init__.py') and FileExists(Ordner + 'python\python.exe') then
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
  if not OrdnerPasst(ExpandConstant('{app}')) then
    Result := CustomMessage('OrdnerBelegt')
  else if not OrdnerSchuetzen and
    (SuppressibleMsgBox(CustomMessage('OrdnerOffen'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES) then
    Result := CustomMessage('OrdnerOffen');
end;
