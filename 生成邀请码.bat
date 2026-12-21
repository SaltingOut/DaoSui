@echo off
chcp 65001 >nul
title 邀请码管理
cd /d "%~dp0"

set "PY=%USERPROFILE%\anaconda3\envs\py312\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "%~dp0邀请码管理.py" %*
echo.
pause
