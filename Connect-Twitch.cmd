@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto python
py -3 Connect.py
goto done
:python
python Connect.py
:done
if errorlevel 1 pause
