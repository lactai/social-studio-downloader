@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Social Studio — YouTube, TikTok & Instagram İndirici

if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam olusturuluyor ve kutuphaneler kuruluyor...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

".venv\Scripts\python.exe" app.py
pause
