@echo off
chcp 65001 >nul
title AI Toner Saver - installa la stampante
cd /d "%~dp0"
echo.
echo  AI TONER SAVER - stampante virtuale
echo  ------------------------------------
echo  Aggiunge la stampante "AI Toner Saver": da qualsiasi programma
echo  stampi li', controlli e pulisci il foglio, poi va sulla stampante vera.
echo.
rem Prepara Python e librerie se serve (versione leggera), senza aprire l'app.
call "%~dp0AVVIA.bat" --prepara
set "OPZ="
choice /c SN /n /m "  Usarla come stampante predefinita del PC? [S/N] "
if errorlevel 2 (echo   ok, resta come stampante in piu'.) else set "OPZ=-Predefinita"
choice /c SN /n /m "  Avviare AI Toner Saver con Windows (icona vicino all'orologio)? [S/N] "
if not errorlevel 2 set "OPZ=%OPZ% -AvvioAutomatico"
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installa_stampante.ps1" %OPZ%
if errorlevel 1 (
  echo.
  echo  Qualcosa non e' andato: i dettagli sono in installa_stampante.log
) else (
  echo.
  echo  Fatto. Apri AI Toner Saver ^> Centro stampa per scegliere la stampante vera.
  start "" "%~dp0AVVIA.bat"
)
echo.
pause
