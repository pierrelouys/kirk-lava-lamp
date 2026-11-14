<#
 Windows entry point: runs scripts/build-and-push.sh inside WSL2 (PSPDEV lives there).
 The bash script itself calls scripts/attach-psp-wsl.ps1 through usbipd-win to hand the PSP to WSL.

 Usage (PowerShell):
   .\scripts\build-and-push.ps1                 # build, stage, push through PSPLink
   .\scripts\build-and-push.ps1 -BuildOnly
   .\scripts\build-and-push.ps1 -Port 10000
#>
param(
  [switch]$BuildOnly,
  [int]$Port = 10000,
  [string]$Distro = ""
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$wslRoot = (& wsl.exe wslpath -a ($root -replace '\\','/')).Trim()
$mode = if ($BuildOnly) { '--build-only' } else { '--push' }
$distroArgs = @(); if ($Distro) { $distroArgs = @('-d', $Distro) }
Write-Host "[ps1] WSL project path: $wslRoot"
& wsl.exe @distroArgs -e bash -lc "cd '$wslRoot' && PSPLINK_PORT=$Port ./scripts/build-and-push.sh $mode"
exit $LASTEXITCODE
