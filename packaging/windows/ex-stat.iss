; The ex-stat installer. Per-user: no admin rights.
;
;   ISCC /DAppVersion=0.1.0 /DBundle=<PyInstaller folder> /O<out> ex-stat.iss
;
; /DSignedUninstallerDir=<folder> makes Inno Setup write the uninstaller to that folder for
; signing, and use the signed copy on the next compile (packaging/windows/build.ps1).

#ifndef AppVersion
  #error Pass /DAppVersion=<version>
#endif
#ifndef Bundle
  #error Pass /DBundle=<the PyInstaller folder>
#endif

[Setup]
AppId=ex-stat
AppName=ex-stat
AppVersion={#AppVersion}
AppVerName=ex-stat {#AppVersion}
AppPublisher=Designs/OS
AppPublisherURL=https://github.com/jedbjorn/ex-stat
AppSupportURL=https://github.com/jedbjorn/ex-stat/issues
VersionInfoVersion={#AppVersion}
VersionInfoDescription=ex-stat setup
DefaultDirName={localappdata}\Programs\ex-stat
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
OutputBaseFilename=ex-stat-setup-{#AppVersion}
SetupIconFile={#SourcePath}\ex-stat.ico
UninstallDisplayIcon={app}\ex-stat-ui.exe
UninstallDisplayName=ex-stat
WizardStyle=modern
ChangesEnvironment=yes
; The picker has no window for Windows to close. Setup stops it itself (see [Code]).
CloseApplications=no
RestartApplications=no
Compression=lzma2
SolidCompression=yes
#ifdef SignedUninstallerDir
SignedUninstaller=yes
SignedUninstallerDir={#SignedUninstallerDir}
#endif

[Tasks]
Name: "path"; Description: "Add ex-stat to PATH, so terminals and AI agents can run it"
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; The runtime folder belongs to the app. Drop files a newer build no longer has.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\ex-stat"; Filename: "{app}\ex-stat-ui.exe"; Comment: "Compare AI chat sessions side by side"
Name: "{userdesktop}\ex-stat"; Filename: "{app}\ex-stat-ui.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ex-stat-ui.exe"; Description: "Open ex-stat"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ex-stat-ui.exe /FI ""USERNAME eq {username}"""; Flags: runhidden; RunOnceId: "StopPicker"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ex-stat.exe /FI ""USERNAME eq {username}"""; Flags: runhidden; RunOnceId: "StopCommandLine"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"

[Code]
const
  EnvironmentKey = 'Environment';

function UserPath(): string;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', Result) then
    Result := '';
end;

function PathPosition(const Paths, Dir: string): Integer;
begin
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';');
end;

procedure AddToUserPath(const Dir: string);
var
  Paths: string;
begin
  Paths := UserPath();
  if PathPosition(Paths, Dir) > 0 then
    exit;
  { Keep the shape of what is there, so that removing Dir puts back exactly the old value. }
  if Paths = '' then
    Paths := Dir
  else if Paths[Length(Paths)] = ';' then
    Paths := Paths + Dir + ';'
  else
    Paths := Paths + ';' + Dir;
  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', Paths);
end;

procedure RemoveFromUserPath(const Dir: string);
var
  Paths: string;
  P: Integer;
begin
  Paths := UserPath();
  P := PathPosition(Paths, Dir);
  if P = 0 then
    exit;
  { P is the position of Dir in Paths: PathPosition searched a copy with one more ';' in front. }
  Delete(Paths, P, Length(Dir));
  if (P <= Length(Paths)) and (Paths[P] = ';') then
    Delete(Paths, P, 1)
  else if (P > 1) and (Paths[P - 1] = ';') then
    Delete(Paths, P - 1, 1);
  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', Paths);
end;

{ A running picker keeps its own files open, so an upgrade could not replace them. Reports
  are plain files on disk: stopping the picker loses nothing but a parse job in progress. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'),
    '/F /IM ex-stat-ui.exe /FI "USERNAME eq ' + GetUserNameString() + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'),
    '/F /IM ex-stat.exe /FI "USERNAME eq ' + GetUserNameString() + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    if WizardIsTaskSelected('path') then
      AddToUserPath(ExpandConstant('{app}'))
    else
      RemoveFromUserPath(ExpandConstant('{app}'));
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    RemoveFromUserPath(ExpandConstant('{app}'));
end;
