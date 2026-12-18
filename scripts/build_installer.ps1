# Build standalone Veil.exe (PyInstaller) + VeilSetup.exe (Inno Setup)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $Root ".venv\Scripts\pyinstaller.exe"

Write-Host "[1/3] Regenerating Veil icons & wizard graphics..."
& $Py (Join-Path $Root "scripts\build_assets.py")

Write-Host "[2/3] Bundling standalone Veil.exe with CUDA 12 & WebEngine..."
& $PyInstaller --noconfirm --clean (Join-Path $Root "Veil.spec")

# Also copy veil.ico into dist\Veil for Start Menu icon reference
Copy-Item (Join-Path $Root "veil\assets\veil.ico") (Join-Path $Root "dist\Veil\veil.ico") -Force

$IsccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 7\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    throw "ISCC.exe (Inno Setup compiler) not found."
}

Write-Host "[3/3] Compiling Windows Installer via $Iscc..."
$StageOut = Join-Path $env:TEMP "veil-iscc-out"
New-Item -ItemType Directory -Force -Path $StageOut | Out-Null
& $Iscc "/O$StageOut" (Join-Path $Root "installer\veil.iss")
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe failed with exit code $LASTEXITCODE."
}
$InstallerDir = Join-Path $Root "dist\installer"
New-Item -ItemType Directory -Force -Path $InstallerDir | Out-Null
Move-Item (Join-Path $StageOut "VeilSetup-*.exe") $InstallerDir -Force

Write-Host "Build complete! Outputs in $Root\dist\"
