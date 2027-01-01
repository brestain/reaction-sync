@echo off
chcp 65001 >nul
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "PATH=%CD%;%PATH%"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON=.venv\Scripts\python.exe"
) else (
    set "PYTHON=python"
)
"%PYTHON%" -c "import numpy, scipy, pysubs2" >nul 2>&1
if errorlevel 1 (
    echo 找不到 Python 或依赖。请查看 README.md 中的安装步骤。
    set "RC=1"
    goto done
)
"%PYTHON%" -u main.py %*
set "RC=%ERRORLEVEL%"
:done
popd
echo.
if not defined REACTION_NO_PAUSE pause
exit /b %RC%
