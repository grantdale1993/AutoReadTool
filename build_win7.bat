@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

REM ============================================================
REM  吸光度自动读取工具 - 32 位打包脚本（Win7/10/11 通用）
REM
REM  使用工作区内自带的 32 位 Python 3.8.10（.python38_x86，含 tkinter）。
REM  若不存在，请先安装【完整版】Python 3.8.10（32 位）到 .python38_x86 目录
REM  （官方安装包自带 tkinter）。不要用 3.9+，那不支持 Win7。
REM  下载：https://www.python.org/downloads/release/python-3810/
REM
REM  32 位 exe 可在 32 位和 64 位的 Win7/8/10/11 上运行（通吃）。
REM  PyInstaller 固定 5.13.2：6.x 官方仅支持 Win8+。
REM ============================================================

set "PYEXE=%~dp0.python38_x86\python.exe"

if not exist "%PYEXE%" (
    echo [错误] 未找到本地 32 位 Python 3.8.10: %PYEXE%
    echo 请先安装完整版 Python 3.8.10（32 位）到 .python38_x86 目录后重试。
    pause
    exit /b 1
)

echo [1/3] 检查 Python 版本...
"%PYEXE%" --version
echo.

echo [2/3] 安装依赖...
"%PYEXE%" -m pip install --upgrade pip
"%PYEXE%" -m pip install -r requirements_win7.txt
if errorlevel 1 ( echo [错误] 依赖安装失败 & pause & exit /b 1 )
echo.

echo [3/3] 使用 PyInstaller 打包...
"%PYEXE%" -m PyInstaller --onefile --windowed --name AutoReadTool_win7_x86 --icon app.ico ^
  --version-file version_info_win7.txt ^
  --add-data "app.ico;." ^
  --hidden-import win32com.client ^
  --hidden-import win32timezone ^
  --hidden-import pywinauto ^
  --hidden-import comtypes ^
  --hidden-import comtypes.stream ^
  --hidden-import pdfplumber ^
  --collect-data pdfminer ^
  main_win7.py
if errorlevel 1 ( echo [错误] 打包失败 & pause & exit /b 1 )

echo.
echo 完成！产物: dist\AutoReadTool_win7_x86.exe
echo 该 exe 可在 Windows 7 / 10 / 11（32 位和 64 位）上运行。
pause
endlocal
