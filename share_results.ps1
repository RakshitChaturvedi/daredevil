param([switch]$Webots)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
  $python=Join-Path $HOME '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
  if(!(Test-Path $python)){$python='python'}
  if($Webots){
    & .\test_connected.ps1 -Webots
    if($LASTEXITCODE -ne 0){throw 'Webots regression failed. See ble_comm/tests/report.html.'}
  }
  & $python ble_comm/tests/share.py
  if($LASTEXITCODE -ne 0){throw 'Report generation failed. Check dependencies and the baseline comparison.'}
} finally {Pop-Location}
