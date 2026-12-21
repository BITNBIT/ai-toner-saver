# Installa la stampante virtuale "AI Toner Saver" e la rende la stampante del PC.
# Si avvia con INSTALLA_STAMPANTE.bat (doppio clic). Windows chiede una sola volta il
# permesso di amministratore, solo per aggiungere stampante e porta.
#
# Come funziona: la stampante usa il driver PDF integrato in Windows ("Microsoft Print
# To PDF") su una porta TCP verso 127.0.0.1:9100, dove l'app AI Toner Saver ascolta.
# Niente driver da scaricare, niente firme digitali, nessun collegamento in rete.
param(
    [switch]$SoloStampante,          # parte da amministratore (richiamata da sola)
    [switch]$Predefinita,            # la rende la stampante predefinita dell'utente
    [switch]$AvvioAutomatico         # avvia l'app con Windows, vicino all'orologio
)
$ErrorActionPreference = 'Stop'
$cartella = $PSScriptRoot
$log = Join-Path $cartella 'installa_stampante.log'
$nome = 'AI Toner Saver'
$porta = 'AI_Toner_Saver_SINK'
$driver = 'Microsoft Print To PDF'

function Scrivi($testo) { $testo | Out-File -FilePath $log -Encoding utf8 -Append; Write-Output $testo }

function E-Amministratore {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Installa-Stampante {
    if (-not (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) {
        Scrivi "Driver '$driver' assente: lo attivo dalle funzionalita' di Windows..."
        Enable-WindowsOptionalFeature -Online -FeatureName 'Printing-PrintToPDFServices-Features' -NoRestart -All | Out-Null
    }
    Get-Printer -Name $nome -ErrorAction SilentlyContinue | Remove-Printer
    Start-Sleep -Seconds 2
    Get-PrinterPort -Name $porta -ErrorAction SilentlyContinue | Remove-PrinterPort
    Add-PrinterPort -Name $porta -PrinterHostAddress '127.0.0.1' -PortNumber 9100
    Add-Printer -Name $nome -DriverName $driver -PortName $porta
    Scrivi "OK - stampante '$nome' installata (driver PDF integrato, porta 127.0.0.1:9100, mai in rete)"
}

try {
    if ($SoloStampante) { Installa-Stampante; exit 0 }

    Remove-Item $log -ErrorAction SilentlyContinue
    if (E-Amministratore) {
        Installa-Stampante
    } else {
        Write-Output 'Windows chiedera'' il permesso di amministratore (solo per aggiungere la stampante)...'
        $p = Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-SoloStampante')
        if ($p.ExitCode -ne 0 -or -not (Get-Printer -Name $nome -ErrorAction SilentlyContinue)) {
            throw "Installazione della stampante non riuscita (permesso negato o errore). Dettagli in $log"
        }
    }

    # Da qui in poi tutto vale per l'utente che ha fatto doppio clic, non per l'amministratore.
    if ($Predefinita) {
        Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Windows' -Name LegacyDefaultPrinterMode -Value 1 -Type DWord
        (New-Object -ComObject WScript.Network).SetDefaultPrinter($nome)
        Scrivi "OK - '$nome' e' la stampante predefinita (Windows non la cambia piu' da solo)"
    }
    if ($AvvioAutomatico) {
        $pyw = @("$cartella\runtime\pythonw.exe", "$cartella\.venv\Scripts\pythonw.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
        $link = Join-Path ([Environment]::GetFolderPath('Startup')) 'AI Toner Saver.lnk'
        $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
        if ($pyw) { $s.TargetPath = $pyw; $s.Arguments = "`"$cartella\app.py`" --sfondo" }
        else { $s.TargetPath = "$cartella\AVVIA.bat"; $s.Arguments = '--sfondo' }
        $s.WorkingDirectory = $cartella
        $s.IconLocation = "$cartella\icona.ico"
        $s.WindowStyle = 7
        $s.Description = 'AI Toner Saver - stampante virtuale'
        $s.Save()
        Scrivi 'OK - AI Toner Saver si avvia con Windows e resta vicino all''orologio'
    }
    exit 0
} catch {
    Scrivi ('ERRORE: ' + ($_ | Out-String))
    exit 1
}
