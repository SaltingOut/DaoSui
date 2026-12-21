@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在重置管理员密码...
echo.
set "PY=%USERPROFILE%\anaconda3\envs\py312\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0重置管理员密码.py"
echo.
pause
