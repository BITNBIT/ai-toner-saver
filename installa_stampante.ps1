# Installa la stampante virtuale "AI Toner Saver".
# Richiede amministrazione (una sola volta). Da eseguire con installa_elevata.bat.
# La stampante usa il driver PDF integrato di Windows ("Microsoft Print To PDF")
# su una porta TCP verso 127.0.0.1:9100, dove l'app AI Toner Saver ascolta.
$ErrorActionPreference = "Stop"
$log = Join-Path $PSScriptRoot "installa_stampante.log"
try {
    # 1) rimuovo eventuali stampante/porta precedenti con lo stesso nome
    Get-Printer -Name "AI Toner Saver" -ErrorAction SilentlyContinue | Remove-Printer
    Start-Sleep -Seconds 2
    Get-PrinterPort -Name "AI_Toner_Saver_SINK" -ErrorAction SilentlyContinue | Remove-PrinterPort
    # 2) porta TCP/IP verso il sink locale (dentro l'app)
    Add-PrinterPort -Name "AI_Toner_Saver_SINK" -PrinterHostAddress "127.0.0.1" -PortNumber 9100
    # 3) stampante con il driver PDF integrato
    Add-Printer -Name "AI Toner Saver" -DriverName "Microsoft Print To PDF" -PortName "AI_Toner_Saver_SINK"
    $ok = "OK - stampante 'AI Toner Saver' installata (driver PDF integrato, porta TCP 127.0.0.1:9100)"
} catch {
    $ok = "ERRORE: " + ($_ | Out-String)
}
$ok | Out-File -FilePath $log -Encoding utf8