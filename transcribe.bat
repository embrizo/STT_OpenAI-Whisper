@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if "%1"=="" goto :gui
if "%1"=="--gui" goto :gui
if "%1"=="--realtime" goto :realtime
if "%1"=="-rt" goto :realtime

.\venv\Scripts\python.exe -u transcribe.py %*
exit /b

:realtime
set "args=%*"
set "args=!args:--realtime =!"
set "args=!args:-rt =!"

:: Fallback if only "--realtime" or "-rt" was passed without any trailing spaces
if "!args!"=="--realtime" set "args="
if "!args!"=="-rt" set "args="

.\venv\Scripts\python.exe -u realtime.py !args!
exit /b

:gui
start "" .\venv\Scripts\pythonw.exe gui.py
exit /b
