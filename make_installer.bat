@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "ISCC="
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%~dp0.python312\innosetup\ISCC.exe" set "ISCC=%~dp0.python312\innosetup\ISCC.exe"

set "FLET=%~dp0.python312\python\Scripts\flet.exe"

echo [1/3] 检查应用主程序...
if not exist "dist\AutoReadTool.exe" (
    echo   未找到 dist\AutoReadTool.exe，开始打包应用...
    "%FLET%" pack main.py --icon "app.ico" --name "AutoReadTool" --product-name "吸光度自动读取工具" --file-description "吸光度自动读取工具" --company-name "Deng XingGuo" --copyright "Copyright 2024" --product-version "1.0.0" --hidden-import pywinauto --hidden-import pywinauto.application --hidden-import win32com.client --hidden-import pynput.keyboard -y
    if errorlevel 1 ( echo [错误] 应用打包失败 & pause & exit /b 1 )
)

echo [2/3] 检查 Inno Setup 编译器...
if "%ISCC%"=="" (
    echo [错误] 未找到 ISCC.exe（Inno Setup 6）
    echo   请安装 Inno Setup 6，或确认其安装路径。
    pause
    exit /b 1
)
echo   使用: %ISCC%

echo [3/3] 编译安装程序...
"%ISCC%" installer.iss
if errorlevel 1 ( echo [错误] 安装程序编译失败 & pause & exit /b 1 )

echo.
echo 完成！安装程序: dist\AutoReadTool_Setup.exe
pause
endlocal
