@echo off
chcp 65001 >nul
title AI 对话机器人 - 启动器
cd /d "%~dp0"
set "PY=%USERPROFILE%\anaconda3\envs\py312\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Continuum\anaconda3\python.exe"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Miniconda3\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0launcher.py" %*
if errorlevel 1 (
  echo.
  echo 启动失败，请根据上面的提示处理，按任意键关闭窗口。
  pause >nul
)
