$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"

& $Py (Join-Path $PSScriptRoot "make_icon.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $Py -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name "MultiSyncAudio" `
    --icon (Join-Path $Root "assets\multisync.ico") `
    --collect-submodules pyaudiowpatch `
    --collect-submodules comtypes `
    --collect-submodules pycaw `
    (Join-Path $Root "multisync\app.py")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
