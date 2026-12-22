#ifndef AppVersion
  #define AppVersion "3.0.0"
#endif
[Setup]
AppId={{6B1F4C52-3E0A-4D8E-9A57-0A1C0D0E0001}
AppName=Ray Color
AppVersion={#AppVersion}
DefaultDirName={autopf}\Ray Color
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=installer_output
OutputBaseFilename=RayColorSetup
SetupIconFile=assets\ray_color.ico
UninstallDisplayIcon={app}\ray_color.ico
WizardStyle=modern
AppMutex=RayColorSingleInstance
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Ray Color"; ValueType: none; Flags: dontcreatekey uninsdeletevalue
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
[Files]
Source: "target\release\ray-color.exe"; DestDir: "{app}"; DestName: "RayColor.exe"; Flags: ignoreversion
Source: "assets\ray_color.ico"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\Ray Color"; Filename: "{app}\RayColor.exe"; IconFilename: "{app}\ray_color.ico"
Name: "{autodesktop}\Ray Color"; Filename: "{app}\RayColor.exe"; IconFilename: "{app}\ray_color.ico"; Tasks: desktopicon
[Run]
Filename: "{app}\RayColor.exe"; Description: "Launch Ray Color"; Flags: nowait postinstall skipifsilent
