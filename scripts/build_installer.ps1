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

$InstallerDir = Join-Path $Root "dist\installer"
New-Item -ItemType Directory -Force -Path $InstallerDir | Out-Null

# [2.5/3] Package lightweight app-only patch zip (~15 MB) for delta updates
$AppVersion = (& $Py -c "import veil; print(veil.__version__)").Trim()
$PatchStage = Join-Path $env:TEMP "veil-patch-stage"
if (Test-Path $PatchStage) { Remove-Item $PatchStage -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $PatchStage "_internal") | Out-Null
Copy-Item (Join-Path $Root "dist\Veil\Veil.exe") (Join-Path $PatchStage "Veil.exe") -Force
Copy-Item (Join-Path $Root "dist\Veil\veil.ico") (Join-Path $PatchStage "veil.ico") -Force
$InternalVeil = Join-Path $Root "dist\Veil\_internal\veil"
if (Test-Path $InternalVeil) {
    Copy-Item $InternalVeil (Join-Path $PatchStage "_internal\veil") -Recurse -Force
}
foreach ($md in @("AGENT.md", "AGENT_QUIET.md", "MEET_AGENT.md", "PIN_REF_AGENT.md", "LICENSE")) {
    $srcMd = Join-Path $Root "dist\Veil\_internal\$md"
    if (Test-Path $srcMd) { Copy-Item $srcMd (Join-Path $PatchStage "_internal\$md") -Force }
}
$PatchZip = Join-Path $InstallerDir "VeilPatch-$AppVersion.zip"
if (Test-Path $PatchZip) { Remove-Item $PatchZip -Force }
Compress-Archive -Path (Join-Path $PatchStage "*") -DestinationPath $PatchZip -CompressionLevel Optimal
Remove-Item $PatchStage -Recurse -Force
Write-Host "[2.5/3] Created lightweight app patch: $PatchZip"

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
Move-Item (Join-Path $StageOut "VeilSetup-*.exe") $InstallerDir -Force

Write-Host "Build complete! Outputs in $Root\dist\"
