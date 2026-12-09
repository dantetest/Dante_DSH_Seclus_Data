; Seclus Data · Windows 安装包（Inno Setup 7）
;
; 编译：
;   iscc /DMyAppVersion=3.0.55 desktop\installer.iss
; build_win.ps1 会自动传入版本号并产出：
;   dist_installer\Seclus_Data_Setup_<ver>_x64.exe
;
; 约定：
;   - 用户级安装（PrivilegesRequired=lowest）→ %LOCALAPPDATA%\Programs\Seclus_Data，无需管理员；
;   - 用户数据在 %LOCALAPPDATA%\Seclus_Data\data（卸载保留）；
;   - 未代码签名：首次运行会有 SmartScreen「未知发布者」，属已知限制。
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
; 受控环境可能禁止写 HKCU Uninstall 键；关掉 Inno 自带写入，
; 由 [Code] 尽力补写，失败不阻断安装。
CreateUninstallRegKey=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut / 创建桌面快捷方式"; GroupDescription: "Additional tasks / 附加任务："; Flags: unchecked

[Files]
Source: "..\dist\Seclus_Data\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName} / 卸载"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} / 立即启动"; Flags: nowait postinstall skipifsilent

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
      // 不阻断安装：开始菜单仍有卸载快捷方式。
    end;
  end;
end;
