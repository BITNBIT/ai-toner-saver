@echo off
rem Installa la stampante virtuale "AI Toner Saver" (chiede conferma amministratore).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installa_stampante.ps1"
type "%~dp0installa_stampante.log"
pause