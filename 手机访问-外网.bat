@echo off
chcp 65001 >nul
title AI 对话机器人 - 手机访问（外网隧道）
cd /d "%~dp0"

set "PY=%USERPROFILE%\anaconda3\envs\py312\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "%~dp0手机访问.py" --tunnel
if errorlevel 1 (
  echo.
  echo 启动失败，请查看上面的提示。按任意键关闭窗口。
  pause >nul
)
