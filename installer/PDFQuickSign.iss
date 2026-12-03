#ifndef MyAppVersion
  #define MyAppVersion "2026.11.25.R42"
#endif

#define MyAppName "PDFQuickSign"
#define MyAppExeName "PDFQuickSign.exe"

[Setup]
AppId={{0D0B455A-6AF4-4E74-A66F-4ED9C912AB75}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=PDFQuickSign
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\Release_installer
OutputBaseFilename=PDFQuickSign_Setup
SetupIconFile=..\PDFQuickSign.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chinesetraditional"; MessagesFile: "compiler:Languages\ChineseTraditional.isl"

[Tasks]
Name: "desktopicon"; Description: "建立桌面捷徑"; GroupDescription: "其他任務："; Flags: unchecked

[Files]
Source: "..\Release_cxfreeze\PDFQuickSign\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PDFQuickSign"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\PDFQuickSign"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "啟動 PDFQuickSign"; Flags: nowait postinstall skipifsilent
