#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{BFB9F15E-366C-4223-9A87-362E6E7F60A0}
AppName=PingChecker
AppVersion={#AppVersion}
AppPublisher=PingChecker
DefaultDirName={localappdata}\Programs\PingChecker
DefaultGroupName=PingChecker
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\dist\installer
OutputBaseFilename=PingCheckerSetup-x64-{#AppVersion}
UninstallDisplayIcon={app}\PingChecker.exe
CloseApplications=yes
RestartApplications=no
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; \
    GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\portable\PingChecker\*"; DestDir: "{app}"; \
    Excludes: ".portable"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\PingChecker"; Filename: "{app}\PingChecker.exe"
Name: "{autoprograms}\PingChecker CLI"; Filename: "{app}\pingchecker-cli.exe"
Name: "{autodesktop}\PingChecker"; Filename: "{app}\PingChecker.exe"; \
    Tasks: desktopicon

[Run]
Filename: "{app}\PingChecker.exe"; Description: "Launch PingChecker"; \
    Flags: nowait postinstall skipifsilent
