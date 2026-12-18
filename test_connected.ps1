param([switch]$Webots,[switch]$Play)
Set-Location $PSScriptRoot
$python=Join-Path $HOME '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if(!(Test-Path $python)){$python='python'}
if($Webots){& $python ble_comm/check.py --webots}else{& $python ble_comm/check.py}
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
if($Play){& $python ble_comm/tests/play.py}
