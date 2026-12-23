@echo off
chcp 65001 >nul
rem Windows 双击入口。真正的启动在 start.py。
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 goto use_py
where python >nul 2>nul
if not errorlevel 1 goto use_python
goto bootstrap

:use_py
py -3 start.py
exit /b %ERRORLEVEL%

:use_python
python start.py
exit /b %ERRORLEVEL%

:bootstrap
rem 连 Python 都没有：自动下载 uv，让 uv 准备好 Python 3.11 再继续。
echo 未找到 Python，正在自动准备运行环境（只需要一次，请稍等）……
set "UV_INSTALL_DIR=%CD%\local\bin"
set "UV_NO_MODIFY_PATH=1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if not exist "local\bin\uv.exe" (
    echo 错误：自动准备运行环境失败，请检查网络后重试。
    echo 也可以手动安装 Python：https://www.python.org/downloads/
    pause
    exit /b 1
)
"local\bin\uv.exe" run --no-project --python 3.11 python start.py
exit /b %ERRORLEVEL%
