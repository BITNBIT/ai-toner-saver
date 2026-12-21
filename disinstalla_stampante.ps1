# Rimuove la stampante virtuale "AI Toner Saver", la sua porta e l'avvio con Windows.
# Si avvia con DISINSTALLA_STAMPANTE.bat. Chiede il permesso di amministratore una volta.
param([switch]$SoloStampante)
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'disinstalla_stampante.log'
function Scrivi($testo) { $testo | Out-File -FilePath $log -Encoding utf8 -Append; Write-Output $testo }
try {
    if ($SoloStampante) {
        Get-Printer -Name 'AI Toner Saver' -ErrorAction SilentlyContinue | Remove-Printer
        Start-Sleep -Seconds 2
        Get-PrinterPort -Name 'AI_Toner_Saver_SINK' -ErrorAction SilentlyContinue | Remove-PrinterPort
        Scrivi 'OK - stampante e porta rimosse'
        exit 0
    }
    Remove-Item $log -ErrorAction SilentlyContinue
    $link = Join-Path ([Environment]::GetFolderPath('Startup')) 'AI Toner Saver.lnk'
    if (Test-Path $link) { Remove-Item $link; Scrivi 'OK - avvio con Windows tolto' }
    $p = Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-SoloStampante')
    if ($p.ExitCode -ne 0) { throw 'Rimozione non riuscita. Se la porta resta: riavvia il servizio "Spooler di stampa" e riprova.' }
    Scrivi 'Fatto. Windows sceglie di nuovo da solo la stampante predefinita al prossimo uso.'
    exit 0
} catch {
    Scrivi ('ERRORE: ' + ($_ | Out-String))
    exit 1
}
