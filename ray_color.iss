#ifndef AppVersion
  #define AppVersion "2.0.0"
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
OutputDir=installer_output
OutputBaseFilename=RayColorSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\ray_color.ico
UninstallDisplayIcon={app}\ray_color.ico
CloseApplications=yes

[Tasks]
; Checked by default; untick it on the "Select Additional Tasks" page to skip the shortcut.
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\RayColor\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; Shipped next to the exe so shortcuts and the uninstaller always have a multi-size icon.
Source: "assets\ray_color.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Ray Color"; Filename: "{app}\RayColor.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ray_color.ico"
Name: "{autodesktop}\Ray Color"; Filename: "{app}\RayColor.exe"; WorkingDir: "{app}"; IconFilename: "{app}\ray_color.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\RayColor.exe"; Description: "Launch Ray Color"; Flags: nowait postinstall skipifsilent
