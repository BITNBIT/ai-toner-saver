@echo off
rem Rimuove la stampante virtuale "AI Toner Saver" (chiede conferma amministratore).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0disinstalla_stampante.ps1"
type "%~dp0disinstalla_stampante.log"
pause