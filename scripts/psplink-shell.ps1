<# Opens an interactive PSPLink shell (pspsh) in WSL while build-and-push.sh keeps usbhostfs running. #>
param([int]$Port = 10000, [string]$Distro = "")
$distroArgs = @(); if ($Distro) { $distroArgs = @('-d', $Distro) }
& wsl.exe @distroArgs -e bash -lc "pspsh -p $Port"
