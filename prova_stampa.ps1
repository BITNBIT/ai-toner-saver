Add-Type -AssemblyName System.Drawing
$doc = New-Object System.Drawing.Printing.PrintDocument
$doc.PrinterSettings.PrinterName = "AI Toner Saver"
$doc.Add_PrintPage({
    param($sender, $e)
    $font = New-Object System.Drawing.Font("Arial", 24)
    $e.Graphics.DrawString("PROVA STAMPA VIRTUALE", $font, [System.Drawing.Brushes]::Black, 50, 50)
    $font.Dispose()
})
$doc.Print()
Write-Output "stampato"
