; ============================================================
; 吸光度自动读取工具 安装脚本（32 位 Win7 版）
; 主程序：AutoReadTool_win7_x86.exe（32 位 tkinter 版）
; 集成 Bullzip PDF Printer（32 位组件，官方支持 Win7 32/64 位）
; ============================================================

#define MyAppName "吸光度自动读取工具"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Deng XingGuo"
#define MyAppExeName "AutoReadTool_win7_x86.exe"

[Setup]
AppId={{7C4E9D1B-5A2F-4E6B-9C8D-3F1E2A5B7D01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AutoReadTool
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=dist
OutputBaseFilename=AutoReadTool_win7_x86_Setup
SetupIconFile=app.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\AutoReadTool_win7_x86.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "pdfprinter\gslite.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsPrinterComponents
Source: "pdfprinter\xpdfsetup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsPrinterComponents
Source: "pdfprinter\Setup_BullzipPDFPrinter_2026_1_0_3002.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsPrinterComponents

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; 安装打印机驱动前必须先启动 Print Spooler 服务，否则 Bullzip 会报"参数无效/非法参数"
Filename: "{sys}\sc.exe"; Parameters: "config Spooler start= auto"; StatusMsg: "正在配置打印服务..."; Flags: runhidden; Check: NeedsPrinterComponents
Filename: "{sys}\sc.exe"; Parameters: "start Spooler"; StatusMsg: "正在启动打印服务..."; Flags: runhidden; Check: NeedsPrinterComponents
; Bullzip 主安装器会自己静默安装同目录的 gslite.exe(Ghostscript Lite) 与 xpdfsetup.exe(Xpdf Lite)。
; 不能单独调用它们：它们不接受 Inno Setup 命令行参数，单独调用会报 "Invalid parameters"。
Filename: "{tmp}\Setup_BullzipPDFPrinter_2026_1_0_3002.exe"; Parameters: "/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ACCEPT_EULA"; StatusMsg: "正在安装 Bullzip PDF Printer（含 Ghostscript/Xpdf）..."; Check: NeedsPrinterComponents

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function IsBullzipInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM, 'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Print\Printers\Bullzip PDF Printer');
end;

function NeedsPrinterComponents: Boolean;
begin
  Result := not IsBullzipInstalled;
end;

// 卸载时联动卸载 Bullzip PDF Printer（用 Code 事件，保证交互式与 /SILENT、/VERYSILENT 卸载都生效）
// Bullzip 默认安装到 Program Files\Bullzip\PDF Printer（64 位系统在 64 位 Program Files）
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  UninsPath: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // 先启动 spooler（删除打印驱动需要）
    Exec(ExpandConstant('{sys}\sc.exe'), 'start Spooler', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    // 卸载 Bullzip（如果安装了）
    if IsBullzipInstalled then
    begin
      UninsPath := '';
      if IsWin64 then
      begin
        if FileExists(ExpandConstant('{pf64}\Bullzip\PDF Printer\unins000.exe')) then
          UninsPath := ExpandConstant('{pf64}\Bullzip\PDF Printer\unins000.exe')
        else if FileExists(ExpandConstant('{pf32}\Bullzip\PDF Printer\unins000.exe')) then
          UninsPath := ExpandConstant('{pf32}\Bullzip\PDF Printer\unins000.exe');
      end
      else
      begin
        if FileExists(ExpandConstant('{pf}\Bullzip\PDF Printer\unins000.exe')) then
          UninsPath := ExpandConstant('{pf}\Bullzip\PDF Printer\unins000.exe');
      end;
      if UninsPath <> '' then
        Exec(UninsPath, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    end;
  end;
end;
