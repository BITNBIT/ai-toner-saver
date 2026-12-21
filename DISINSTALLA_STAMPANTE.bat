@echo off
chcp 65001 >nul
title AI Toner Saver - rimuovi la stampante
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0disinstalla_stampante.ps1"
echo.
pause
