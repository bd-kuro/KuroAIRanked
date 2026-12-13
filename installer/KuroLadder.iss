; KuroLadder installer (Inno Setup 6.6 or newer). Build it with build_installer.ps1, which stages the files
; and passes AppVersion and StageDir; see the notes at the top of that script.
;
; Installs for the current user only (no admin prompt) to %LOCALAPPDATA%\Programs\KuroLadder.
; The player's ladder, replays, logs and settings live in %LOCALAPPDATA%\KuroLadder: a different folder, which
; this installer and its uninstaller never touch. In-app updates keep working because the install folder
; belongs to the user and is writable.

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=1.2.3 /DStageDir=... KuroLadder.iss (build_installer.ps1 does this)
#endif
#ifndef StageDir
  #error Pass the staged app folder: ISCC /DStageDir=C:\path\to\stage (build_installer.ps1 does this)
#endif
#if Ver < EncodeVer(6, 6, 0)
  #error Inno Setup 6.6 or newer is needed (it has the dark wizard: WizardStyle=modern dark).
#endif

#define AppName "KuroLadder"
#define AppExe "{app}\runtime\pythonw.exe"
#define AppArgs "-m kuroladder.desktop"
#define AppIcon "{app}\app\kuroladder\web\icon.ico"
; same taskbar identity as the app window (desktop.py APP_ID, winutil.APP_ID), so pins and the Start entry group together
#define AppUserModel "Kuro.KuroLadder"

[Setup]
AppId={{B952DAE1-DBA4-46C2-B939-FC309A915203}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Kuro
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
; per-user install, no UAC prompt; {localappdata}\Programs is where per-user apps go on Windows 10/11
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
DisableReadyPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 10 1809 or newer (dark title bars, WebView2)
MinVersion=10.0.17763
WizardStyle=modern dark
SetupIconFile={#StageDir}\app\kuroladder\web\icon.ico
UninstallDisplayIcon={#AppIcon}
UninstallDisplayName={#AppName}
OutputBaseFilename=KuroLadder-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
; the desktop app holds this mutex while its window is open (desktop.py MUTEX_NAME): Setup and the uninstaller
; ask the player to close KuroLadder first
AppMutex=KuroLadder.Desktop
; the app's server (pythonw.exe from {app}\runtime) may be running without a window: let Windows close it
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put a KuroLadder shortcut on the desktop"; GroupDescription: "Shortcuts:"; Flags: unchecked

[InstallDelete]
; a fresh copy of the code and the Python runtime on every install (no leftovers from older versions or updates)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "__pycache__,*.pyc,*.kl_new,dev.json,my_links.json,\data"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; IconFilename: "{#AppIcon}"; AppUserModelID: "{#AppUserModel}"; Comment: "Your private StarCraft II ranked ladder"
Name: "{autodesktop}\{#AppName}"; Filename: "{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; IconFilename: "{#AppIcon}"; AppUserModelID: "{#AppUserModel}"; Comment: "Your private StarCraft II ranked ladder"; Tasks: desktopicon

[Run]
Filename: "{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; Description: "Start KuroLadder"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; files in-app updates added after the install, and Python's caches. Only inside {app}: the player's data in
; %LOCALAPPDATA%\KuroLadder is never listed here. Extra maps the player dropped into {app}\maps stay.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime"
Type: dirifempty; Name: "{app}\maps"
Type: dirifempty; Name: "{app}"

[Code]
// Belt and braces: never install into (or uninstall from) the folder that holds the player's data.
function SameAsDataDir(Dir: String): Boolean;
begin
  Result := CompareText(RemoveBackslashUnlessRoot(Dir), ExpandConstant('{localappdata}\KuroLadder')) = 0;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and SameAsDataDir(ExpandConstant('{app}')) then
  begin
    MsgBox('KuroLadder cannot be installed into its own save folder (' + ExpandConstant('{app}') + ').', mbError, MB_OK);
    Result := False;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := not SameAsDataDir(ExpandConstant('{app}'));
  if not Result then
    MsgBox('This KuroLadder was installed into its save folder; uninstall stopped so your ladder is not deleted.', mbError, MB_OK);
end;
