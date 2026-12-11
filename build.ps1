# Builds the packaged app: dist\SortiFy\SortiFy.exe, zipped as dist\SortiFy.zip.
# Whoever unzips it can run SortiFy.exe without installing Python.
# Needs: pip install -r requirements.txt pyinstaller
# Run from this folder:  powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m PyInstaller main.py `
    --name SortiFy `
    --windowed `
    --noconfirm --clean `
    --icon assets\icon_for_window.jpg `
    --add-data "assets\icon_for_window.jpg;assets" `
    --collect-submodules winrt `
    --exclude-module kaggle
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

# --windowed: no console window. --add-data: only the window icon, not the sample images.
# --collect-submodules winrt: the Windows packages the image viewer helper imports.
# --exclude-module kaggle: only used to download the sample dataset.

# Zipped for sending. Retried: the antivirus may still be scanning the new files
foreach ($try in 1..5) {
    try { Compress-Archive -Path dist\SortiFy -DestinationPath dist\SortiFy.zip -Force; break }
    catch { if ($try -eq 5) { throw } ; Start-Sleep -Seconds 3 }
}
$size = [math]::Round((Get-Item dist\SortiFy.zip).Length / 1MB)
Write-Host "Built dist\SortiFy\SortiFy.exe and dist\SortiFy.zip ($size MB)"
