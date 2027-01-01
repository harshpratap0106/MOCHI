<#
.SYNOPSIS
Builds a 1-click portable Windows executable (Mochi.exe + bundled assets) and release ZIP.
#>
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "Checking PyInstaller..." -ForegroundColor Cyan
$hasPyInstaller = python -c "import importlib.util; print(1 if importlib.util.find_spec('PyInstaller') else 0)"
if ($hasPyInstaller.Trim() -ne "1") {
    Write-Host "Installing PyInstaller..." -ForegroundColor Yellow
    python -m pip install --upgrade pyinstaller
}

if (Test-Path "$Root\build") { Remove-Item "$Root\build" -Recurse -Force }
if (Test-Path "$Root\dist") { Remove-Item "$Root\dist" -Recurse -Force }

Write-Host "Building Mochi.exe (bundled with assets/)..." -ForegroundColor Cyan
python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name "Mochi" `
    --icon "assets\sprites\bird.ico" `
    --add-data "assets;assets" `
    --exclude-module "torch" `
    --exclude-module "tensorflow" `
    --exclude-module "keras" `
    --exclude-module "tensorboard" `
    --exclude-module "matplotlib" `
    --exclude-module "pandas" `
    --exclude-module "IPython" `
    --exclude-module "jupyter" `
    --exclude-module "notebook" `
    --exclude-module "numba" `
    --exclude-module "llvmlite" `
    --exclude-module "pyarrow" `
    --exclude-module "sklearn" `
    --exclude-module "pytest" `
    --hidden-import "win32timezone" `
    --hidden-import "wikipedia" `
    --hidden-import "cv2" `
    --hidden-import "scipy.io.wavfile" `
    --hidden-import "sounddevice" `
    --hidden-import "speech_recognition" `
    app.py

$ZipOut = "$Root\dist\Mochi-Windows-Portable.zip"
if (Test-Path $ZipOut) { Remove-Item $ZipOut -Force }
Compress-Archive -Path "$Root\dist\Mochi\*" -DestinationPath $ZipOut -CompressionLevel Optimal

Write-Host ""
Write-Host "Done! 1-Click EXE folder : $Root\dist\Mochi\Mochi.exe" -ForegroundColor Green
Write-Host "Done! GitHub Release ZIP : $ZipOut" -ForegroundColor Green
