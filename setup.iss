; The installer of MemoryPilot. Made by build.ps1. Installs for one user, so no administrator is needed.
#define Version "1.0.0"
[Setup]
AppId={{6B0E3B52-7C1D-4B7E-9A55-6D1E1F4C8A21}
AppName=MemoryPilot
AppVersion={#Version}
AppPublisher=H&L Software
AppPublisherURL=https://hnlsoftware.in
AppSupportURL=https://hnlsoftware.in
AppCopyright=Designed by H&L Software
VersionInfoVersion={#Version}
VersionInfoDescription=MemoryPilot, designed by H&L Software
DefaultDirName={localappdata}\Programs\MemoryPilot
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=dist
OutputBaseFilename=MemoryPilot-Setup
SetupIconFile=web\icon.ico
UninstallDisplayIcon={app}\MemoryPilot.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: startup; Description: "Start MemoryPilot with Windows (quietly, without its screen)"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MemoryPilot\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\MemoryPilot"; Filename: "{app}\MemoryPilot.exe"
Name: "{userdesktop}\MemoryPilot"; Filename: "{app}\MemoryPilot.exe"
Name: "{userstartup}\MemoryPilot"; Filename: "{app}\MemoryPilot.exe"; Parameters: "--quiet"; Tasks: startup

[Run]
Filename: "{app}\MemoryPilot.exe"; Description: "Open MemoryPilot"; Flags: nowait postinstall

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im MemoryPilot.exe"; Flags: runhidden; RunOnceId: "Stop"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im MemoryPilot.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;
