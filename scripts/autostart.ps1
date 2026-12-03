# Opt-in current-user startup using the Windows Startup folder. No admin required.
param([switch]$Remove,[string]$Config = "")
$ErrorActionPreference = "Stop"
$startup=[Environment]::GetFolderPath("Startup")
$linkPath=Join-Path $startup "WeMass.lnk"
if ($Remove) { Remove-Item -LiteralPath $linkPath -ErrorAction SilentlyContinue; exit }
$start=Join-Path $PSScriptRoot "start.ps1"
$wsh=New-Object -ComObject WScript.Shell
$link=$wsh.CreateShortcut($linkPath)
$link.TargetPath=(Get-Command powershell.exe).Source
$link.Arguments='-NoProfile -File "'+$start+'"'
if ($Config) {
  $cfg=(Resolve-Path -LiteralPath $Config).Path
  $link.Arguments+=' -Config "'+$cfg+'"'
}
$link.WorkingDirectory=(Split-Path -Parent $PSScriptRoot)
$link.Description="WeMass local workbench"
$link.Save()
Write-Output "WeMass current-user startup shortcut created. Windows execution policy still applies."
