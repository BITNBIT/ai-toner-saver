# Rimuove la stampante virtuale "AI Toner Saver" e la sua porta.
# Richiede amministrazione. Da eseguire con disinstalla_elevata.bat.
$ErrorActionPreference = "Stop"
$log = Join-Path $PSScriptRoot "disinstalla_stampante.log"
try {
    Get-Printer -Name "AI Toner Saver" -ErrorAction SilentlyContinue | Remove-Printer
    Start-Sleep -Seconds 2
    Get-PrinterPort -Name "AI_Toner_Saver_SINK" -ErrorAction SilentlyContinue | Remove-PrinterPort
    $ok = "OK - stampante 'AI Toner Saver' e porta rimosse"
} catch {
    $ok = "ERRORE: " + ($_ | Out-String) + "`nSe la porta non si rimuove: riavvia il servizio 'Spooler di stampa' e rilancia."
}
$ok | Out-File -FilePath $log -Encoding utf8