<#
.SYNOPSIS
    Installs MultiSync Audio to %LOCALAPPDATA%\Programs\MultiSyncAudio and creates Start Menu + Desktop shortcuts.
#>
param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$AppName = "MultiSync Audio"
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\MultiSyncAudio"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$StartShortcut = Join-Path $StartMenuDir "$AppName.lnk"
$DesktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"
$RegKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MultiSyncAudio"

if ($Uninstall) {
    Remove-Item -LiteralPath $StartShortcut -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $DesktopShortcut -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $RegKey -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $InstallDir) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force
    }
    Write-Host "MultiSync Audio has been uninstalled."
    exit 0
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistExe = Join-Path $RepoRoot "dist\MultiSyncAudio\MultiSyncAudio.exe"
$IconPath = Join-Path $RepoRoot "assets\multisync.ico"

if (-not (Test-Path -LiteralPath $DistExe)) {
    throw "Standalone executable not found at $DistExe. Build it first or run installer\build_exe.ps1."
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Copy-Item -Path (Join-Path $RepoRoot "dist\MultiSyncAudio\*") -Destination $InstallDir -Recurse -Force
if (Test-Path -LiteralPath $IconPath) {
    Copy-Item -LiteralPath $IconPath -Destination (Join-Path $InstallDir "multisync.ico") -Force
}

$InstalledExe = Join-Path $InstallDir "MultiSyncAudio.exe"
$InstalledIcon = Join-Path $InstallDir "multisync.ico"

$WshShell = New-Object -ComObject WScript.Shell
foreach ($LnkPath in @($StartShortcut, $DesktopShortcut)) {
    $Shortcut = $WshShell.CreateShortcut($LnkPath)
    $Shortcut.TargetPath = $InstalledExe
    $Shortcut.WorkingDirectory = $InstallDir
    $Shortcut.Description = "Multi-Device Bluetooth Audio Sharing for Windows"
    if (Test-Path -LiteralPath $InstalledIcon) {
        $Shortcut.IconLocation = $InstalledIcon
    }
    $Shortcut.Save()
}

# Register in Windows Installed Apps (Add or Remove Programs)
New-Item -Path $RegKey -Force | Out-Null
Set-ItemProperty -Path $RegKey -Name "DisplayName" -Value $AppName
Set-ItemProperty -Path $RegKey -Name "DisplayVersion" -Value "1.0.0"
Set-ItemProperty -Path $RegKey -Name "Publisher" -Value "MultiSync Audio"
Set-ItemProperty -Path $RegKey -Name "InstallLocation" -Value $InstallDir
if (Test-Path -LiteralPath $InstalledIcon) {
    Set-ItemProperty -Path $RegKey -Name "DisplayIcon" -Value $InstalledIcon
}
$UninstallCmd = "powershell.exe -ExecutionPolicy Bypass -File `"$InstallDir\uninstall.ps1`" -Uninstall"
Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $InstallDir "uninstall.ps1") -Force
Set-ItemProperty -Path $RegKey -Name "UninstallString" -Value $UninstallCmd
Set-ItemProperty -Path $RegKey -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $RegKey -Name "NoRepair" -Value 1 -Type DWord

Write-Host "Installed $AppName to $InstallDir"
Write-Host "Shortcuts created on Desktop and Start Menu."
