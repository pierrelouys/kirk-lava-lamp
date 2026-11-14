<#
 Windows entry point for tools/psplink/run.sh (build + run) inside WSL2.
   .\tools\psplink\run.ps1
   .\tools\psplink\run.ps1 -BuildOnly -Clean
   .\tools\psplink\run.ps1 -Mask 0x02 -Blobs 6 -M3DFont
#>
param([switch]$BuildOnly, [switch]$Clean, [string]$Mask = "", [int]$Blobs = 0, [switch]$M3DFont, [int]$Port = 10000, [string]$Distro = "")
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$wslRoot = (& wsl.exe wslpath -a ($root -replace '\\','/')).Trim()
$a = @()
if ($BuildOnly) { $a += '--build-only' }
if ($Clean)     { $a += '--clean' }
if ($Mask)      { $a += '--mask'; $a += $Mask }
if ($Blobs -gt 0) { $a += '--blobs'; $a += "$Blobs" }
if ($M3DFont)   { $a += '--m3dfont' }
$d = @(); if ($Distro) { $d = @('-d', $Distro) }
& wsl.exe @d -e bash -lc "cd '$wslRoot' && PSPLINK_PORT=$Port tools/psplink/run.sh $($a -join ' ')"
exit $LASTEXITCODE
