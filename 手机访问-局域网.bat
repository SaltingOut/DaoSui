@echo off
chcp 65001 >nul
title AI 对话机器人 - 手机访问（局域网）
cd /d "%~dp0"

net session >nul 2>&1
if %errorlevel% neq 0 (
  echo 正在请求管理员权限，用于放行防火墙端口...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

netsh advfirewall firewall delete rule name="AI助手-5000" >nul 2>&1
netsh advfirewall firewall add rule name="AI助手-5000" dir=in action=allow protocol=TCP localport=5000 >nul
echo 防火墙已放行 5000 端口。

set "PY=%USERPROFILE%\anaconda3\envs\py312\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" "%~dp0手机访问.py"
if errorlevel 1 (
  echo.
  echo 启动失败，请查看上面的提示。按任意键关闭窗口。
  pause >nul
)
