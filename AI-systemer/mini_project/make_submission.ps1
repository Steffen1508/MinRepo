# Pakker afleveringen jf. kursussiden: rapport (PDF) + al kode til at bygge containeren + klientkode.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$pdf = Join-Path $root "report\rapport.pdf"
if (-not (Test-Path $pdf)) {
    Write-Warning "report\rapport.pdf mangler - konverter rapport.md til PDF foerst (pandoc eller VS Code 'Markdown PDF')."
}
$stage = Join-Path $env:TEMP "skywatch_submission"
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $stage | Out-Null

robocopy (Join-Path $root "server") (Join-Path $stage "server") /E /XD __pycache__ .pytest_cache data /XF *.db *.db-* *.log .env.server /NFL /NDL /NJH /NJS | Out-Null
robocopy (Join-Path $root "client") (Join-Path $stage "client") /E /XD __pycache__ /NFL /NDL /NJH /NJS | Out-Null
Copy-Item (Join-Path $root "README.md") $stage
if (Test-Path $pdf) { Copy-Item $pdf $stage }

$zip = Join-Path $root "skywatch_submission.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path "$stage\*" -DestinationPath $zip
Write-Host "Oprettet: $zip"
Get-ChildItem $stage -Recurse -File | Select-Object -ExpandProperty FullName | ForEach-Object { $_.Replace("$stage\", "  ") }
exit 0
