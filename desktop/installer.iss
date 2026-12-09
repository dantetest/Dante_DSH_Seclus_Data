; Seclus Data - Windows installer (Inno Setup 7)
; ASCII-only on purpose (Inno Setup reads non-BOM UTF-8 as ANSI; keep it ASCII
; so any editor can touch this file safely).
;
; Build:
;   iscc /DMyAppVersion=3.0.55 desktop\installer.iss
; build_win.ps1 passes the version and produces:
;   dist_installer\Seclus_Data_Setup_<ver>_x64.exe
;
; Conventions:
;   - per-user install (PrivilegesRequired=lowest) -> %LOCALAPPDATA%\Programs\Seclus_Data
;   - user data lives in %LOCALAPPDATA%\Seclus_Data\data (kept on uninstall)
;   - unsigned: SmartScreen shows "Unknown publisher" (known limitation)
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#define MyAppName "Seclus Data"
#define MyAppNameShort "Seclus_Data"
#define MyAppPublisher "Sichuan Buluoqian Technology Co., Ltd."
#define MyAppExeName "Seclus_Data.exe"

[Setup]
AppId={{7C2F1A64-9B3D-4E58-8A21-5D6B0F3C9E72}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppNameShort}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist_installer
OutputBaseFilename={#MyAppNameShort}_Setup_{#MyAppVersion}_x64
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\app.ico
UninstallDisplayName={#MyAppName}
; Some managed Windows environments deny HKCU uninstall-key writes; disable the
; built-in write and try again in [Code] without failing the install.
CreateUninstallRegKey=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional tasks:"; Flags: unchecked

[Files]
Source: "..\dist\Seclus_Data\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\data\cache"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  UninstallKey: String;
begin
  if CurStep = ssPostInstall then
  begin
    UninstallKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7C2F1A64-9B3D-4E58-8A21-5D6B0F3C9E72}_is1';
    try
      RegWriteStringValue(HKCU, UninstallKey, 'DisplayName', ExpandConstant('{#MyAppName}'));
      RegWriteStringValue(HKCU, UninstallKey, 'DisplayVersion', ExpandConstant('{#MyAppVersion}'));
      RegWriteStringValue(HKCU, UninstallKey, 'Publisher', ExpandConstant('{#MyAppPublisher}'));
      RegWriteStringValue(HKCU, UninstallKey, 'InstallLocation', ExpandConstant('{app}'));
      RegWriteStringValue(HKCU, UninstallKey, 'DisplayIcon', ExpandConstant('{app}\app.ico'));
      RegWriteStringValue(HKCU, UninstallKey, 'UninstallString',
                          '"' + ExpandConstant('{uninstallexe}') + '"');
      RegWriteDWordValue(HKCU, UninstallKey, 'NoModify', 1);
      RegWriteDWordValue(HKCU, UninstallKey, 'NoRepair', 1);
    except
      // Do not fail the install; the Start Menu still has the uninstall link.
    end;
  end;
end;
