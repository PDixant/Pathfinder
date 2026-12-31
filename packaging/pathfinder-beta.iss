; Windows installer for Pathfinder Beta (Inno Setup 6.3 or newer), after packaging/pathfinder-beta.spec:
;     iscc /DAppVersion=1.10.0 /DBuild=abc1234 packaging\pathfinder-beta.iss
; A second app: its own AppId, folder, shortcuts and data (%APPDATA%\PathfinderBeta). It never touches Pathfinder.
; Not signed. A build with an update key updates itself (docs/NATIVE_UPDATES.md). Uninstalling keeps your data.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef Build
  #define Build "local"
#endif

[Setup]
AppId={{6E0B7C52-3F4D-4B1A-8E57-90C2D4A1F7B3}
AppName=Pathfinder Beta
AppVersion={#AppVersion}
AppVerName=Pathfinder Beta {#AppVersion} ({#Build}), unsigned test build
AppPublisher=Dixant Patel
AppPublisherURL=https://github.com/PDixant/Pathfinder
AppSupportURL=https://github.com/PDixant/Pathfinder/issues
AppCopyright=Copyright (c) 2026 Dixant Patel
VersionInfoVersion={#AppVersion}
VersionInfoCompany=Dixant Patel
VersionInfoDescription=Pathfinder Beta installer (unsigned test build)
VersionInfoProductName=Pathfinder Beta
DefaultDirName={localappdata}\Programs\Pathfinder Beta
DefaultGroupName=Pathfinder Beta
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=PathfinderBetaSetup-unsigned
SetupIconFile=..\jobwatcher\assets\icon.ico
UninstallDisplayIcon={app}\Pathfinder Beta.exe
UninstallDisplayName=Pathfinder Beta
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Put Pathfinder Beta on the Desktop"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Pathfinder Beta\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Pathfinder Beta"; Filename: "{app}\Pathfinder Beta.exe"; AppUserModelID: "PDixant.Pathfinder.Beta"
Name: "{autodesktop}\Pathfinder Beta"; Filename: "{app}\Pathfinder Beta.exe"; AppUserModelID: "PDixant.Pathfinder.Beta"; Tasks: desktopicon

[Run]
Filename: "{app}\Pathfinder Beta.exe"; Description: "Open Pathfinder Beta"; Flags: nowait postinstall skipifsilent
; An update started by the app runs silently; this opens the new version when it's in.
Filename: "{app}\Pathfinder Beta.exe"; Flags: nowait; Check: RelaunchAsked

[Code]
function RelaunchAsked: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;
