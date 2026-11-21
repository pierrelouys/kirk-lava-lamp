# Windows entry point: runs tools/psplink/run.sh inside WSL2.
param([int]$Port = 10000, [string]$Distro = "")
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$wslRoot = (& wsl.exe wslpath -a ($root -replace '\\','/')).Trim()
$d = @(); if ($Distro) { $d = @('-d', $Distro) }
& wsl.exe @d -e bash -lc "cd '$wslRoot' && PSPLINK_PORT=$Port tools/psplink/run.sh"
exit $LASTEXITCODE
