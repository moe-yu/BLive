@echo off
rem Windows 双击入口。真正的启动在 start.py。
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 start.py
    exit /b %ERRORLEVEL%
)
where python >nul 2>nul
if errorlevel 1 (
    echo 错误：未找到 Python 3。请先安装 Python 或 uv。
    pause
    exit /b 1
)
python start.py
exit /b %ERRORLEVEL%
