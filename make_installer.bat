@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "ISCC="
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

echo [1/2] 检查 WIN7 版主程序...
if not exist "dist\AutoReadTool_win7_x86.exe" (
    echo [错误] 未找到 dist\AutoReadTool_win7_x86.exe
    echo   请先运行 build_win7.bat 完成打包。
    pause
    exit /b 1
)

echo [2/2] 检查 Inno Setup 编译器...
if "%ISCC%"=="" (
    echo [错误] 未找到 ISCC.exe（Inno Setup 6）
    echo   请安装 Inno Setup 6，或确认其安装路径。
    pause
    exit /b 1
)
echo   使用: %ISCC%

echo 编译安装程序...
"%ISCC%" installer_win7_x86.iss
if errorlevel 1 ( echo [错误] 安装程序编译失败 & pause & exit /b 1 )

echo.
echo 完成！安装程序: dist\AutoReadTool_win7_x86_Setup.exe
pause
endlocal
