param([string]$Config = "")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if ($Config) {
  foreach ($line in Get-Content -LiteralPath $Config) {
    if ($line -match '^\s*(WEMASS_WEFLOW_TOKEN|WEMASS_MODEL_TOKEN|WEMASS_IDENTITY|WEMASS_PORT|WEMASS_DATA)=(.*)$') {
      [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], "Process")
    }
  }
}
if (-not (Test-Path .venv\Scripts\python.exe)) {
  py -3 -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw "Python environment creation failed" }
  & .venv\Scripts\python.exe -m pip install -r requirements.txt
  if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
}
& .venv\Scripts\python.exe app.py
