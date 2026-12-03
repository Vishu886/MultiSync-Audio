; Inno Setup Script for MultiSync Audio (optional setup wizard compiler)
[Setup]
AppName=MultiSync Audio
AppVersion=1.0.0
AppPublisher=MultiSync Audio
DefaultDirName={localappdata}\Programs\MultiSyncAudio
DefaultGroupName=MultiSync Audio
OutputDir=..\dist
OutputBaseFilename=MultiSyncAudio-Setup-1.0.0
SetupIconFile=..\assets\multisync.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "..\dist\MultiSyncAudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MultiSync Audio"; Filename: "{app}\MultiSyncAudio.exe"
Name: "{group}\Uninstall MultiSync Audio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\MultiSync Audio"; Filename: "{app}\MultiSyncAudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MultiSyncAudio.exe"; Description: "Launch MultiSync Audio"; Flags: nowait postinstall skipifsilent
