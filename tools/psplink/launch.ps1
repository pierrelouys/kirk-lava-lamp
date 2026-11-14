<#
 Windows entry point for tools/psplink/launch.sh (run the already built app, no compiling) inside WSL2.
   .\tools\psplink\launch.ps1
   .\tools\psplink\launch.ps1 -Mask 0x02 -Blobs 6
#>
param([string]$Mask = "", [int]$Blobs = 0, [switch]$M3DFont, [switch]$RestageBuild, [int]$Port = 10000, [string]$Distro = "")
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$wslRoot = (& wsl.exe wslpath -a ($root -replace '\\','/')).Trim()
$a = @()
if ($Mask)      { $a += '--mask'; $a += $Mask }
if ($Blobs -gt 0) { $a += '--blobs'; $a += "$Blobs" }
if ($M3DFont)   { $a += '--m3dfont' }
if ($RestageBuild) { $a += '--restage-build' }
$d = @(); if ($Distro) { $d = @('-d', $Distro) }
& wsl.exe @d -e bash -lc "cd '$wslRoot' && PSPLINK_PORT=$Port tools/psplink/launch.sh $($a -join ' ')"
exit $LASTEXITCODE
