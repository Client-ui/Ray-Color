#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B1F4C52-3E0A-4D8E-9A57-0A1C0D0E0001}
AppName=Ray Color
AppVersion={#AppVersion}
AppPublisher=Ray Color
DefaultDirName={autopf}\Ray Color
DefaultGroupName=Ray Color
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\installer_output
OutputBaseFilename=RayColorSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\RayColor.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\RayColor\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Ray Color"; Filename: "{app}\RayColor.exe"
Name: "{autodesktop}\Ray Color"; Filename: "{app}\RayColor.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\RayColor.exe"; Description: "Launch Ray Color"; Flags: nowait postinstall skipifsilent
