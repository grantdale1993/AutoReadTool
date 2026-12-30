@echo off
chcp 65001 >nul
setlocal

echo ========================================
echo   吸光度自动读取工具 - 打包脚本 (flet pack)
echo ========================================
echo.

cd /d "%~dp0"

set "PYEXE=%~dp0.python312\python\python.exe"
set "FLET=%~dp0.python312\python\Scripts\flet.exe"

if not exist "%PYEXE%" (
    echo [错误] 未找到本地 Python: %PYEXE%
    echo 请先安装打包组件后再运行本脚本。
    pause
    exit /b 1
)

if not exist "%FLET%" (
    echo [错误] 未找到 flet CLI: %FLET%
    pause
    exit /b 1
)

echo [1/2] 检查打包依赖...
"%PYEXE%" -c "import flet, pywinauto, win32com.client, pynput" >nul 2>&1
if errorlevel 1 (
    echo [警告] 依赖缺失，正在安装（使用阿里云镜像）...
    "%PYEXE%" -m pip install --no-warn-script-location -i https://mirrors.aliyun.com/pypi/simple/ flet flet-desktop pyinstaller pywinauto pywin32 pynput
    if errorlevel 1 (
        echo [错误] 依赖安装失败
        pause
        exit /b 1
    )
)

echo [2/2] 开始打包 (flet pack)...
"%FLET%" pack main.py ^
  --icon "app.ico" ^
  --name "AutoReadTool" ^
  --product-name "吸光度自动读取工具" ^
  --file-description "吸光度自动读取工具" ^
  --company-name "Deng XingGuo" ^
  --copyright "Copyright 2024" ^
  --product-version "1.0.0" ^
  --hidden-import pywinauto ^
  --hidden-import pywinauto.application ^
  --hidden-import win32com.client ^
  --hidden-import pynput.keyboard ^
  -y

if errorlevel 1 (
    echo [错误] 打包失败
    pause
    exit /b 1
)

echo.
echo ========================================
echo   打包完成！产物在 dist 目录下
echo ========================================
pause
endlocal
