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
AppCopyright=Copyright (c) 2026 Sebastian Jansen. Alle Rechte vorbehalten.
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

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; alten Programmstand vollständig ersetzen (Einstellungen liegen woanders und bleiben)
Type: filesandordirs; Name: "{app}\kern"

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

{ Bei einer Installation ohne Fenster (/VERYSILENT /DIR=...) gilt dasselbe }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not OrdnerPasst(ExpandConstant('{app}')) then
    Result := CustomMessage('OrdnerBelegt');
end;
