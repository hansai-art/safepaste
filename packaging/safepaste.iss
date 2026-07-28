; Inno Setup 腳本：把 PyInstaller 產出的資料夾包成一個雙擊即可安裝的 safepaste-setup.exe
;
; PrivilegesRequired=lowest 是刻意的：裝在使用者自己的 AppData 底下，不需要系統管理員權限。
; 企業筆電多半不給一般員工管理員權限，要求提權等於這個安裝檔對半數目標使用者無效。

#define MyAppName "安心貼 safepaste"
#define MyAppExeName "safepaste.exe"
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

[Setup]
AppId={{9C4B2F1E-6D3A-4E7B-9F52-0A1B8C7D6E5F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=hansai-art
AppPublisherURL=https://github.com/hansai-art/safepaste
DefaultDirName={autopf}\safepaste
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputBaseFilename=safepaste-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE

[Languages]
Name: "chinesetraditional"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "建立桌面捷徑"; GroupDescription: "額外工作："

[Files]
Source: "..\dist\safepaste\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即啟動安心貼"; Flags: nowait postinstall skipifsilent
