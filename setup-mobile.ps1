param([switch]$InstallRelay, [switch]$RemoveRelay, [switch]$PrepareOnly)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$state=Join-Path $env:LOCALAPPDATA 'JarvisMesh'
$envDir=Join-Path $root 'runtime\mobile-env'
$py=Join-Path $envDir 'Scripts\python.exe'
[IO.Directory]::CreateDirectory($state)|Out-Null
if(!(Test-Path $py)){
    if($env:JARVIS_BOOTSTRAP_PY){ & $env:JARVIS_BOOTSTRAP_PY -m venv $envDir } else { py -3.11 -m venv $envDir }
    if($LASTEXITCODE){ throw 'Need Python 3.11' }
}
if(!(Test-Path "$envDir\mobile.ready")){
    $tools=Join-Path $root 'runtime\tools'
    $offline=@()
    if((Test-Path "$root\runtime\compact-base") -and (Test-Path "$tools\qrcode-8.2-py3-none-any.whl")){
        $offline=@('--no-index','--find-links',$tools,'--no-compile')
    }
    & $py -m pip install --disable-pip-version-check @offline 'qrcode[pil]==8.2' 'cryptography>=43' 'websockets==16.0'
    if($LASTEXITCODE){ throw 'Failed to install mobile packages' }
    & $py -B -c 'import qrcode, PIL.Image, cryptography.x509, websockets.asyncio.client'
    if($LASTEXITCODE){ throw 'Mobile runtime verification failed' }
    New-Item -ItemType File "$envDir\mobile.ready" | Out-Null
}
if($PrepareOnly){return}
if($RemoveRelay -or $InstallRelay){
  $target=(Get-Content "$state\endpoints.json" -Raw|ConvertFrom-Json).vps
  if(!$target){throw 'Mobile relay requires a configured VPS endpoint'}
}
if($RemoveRelay){
    & $py -B "$root\mesh\relay.py" remove
    if($LASTEXITCODE){throw 'Relay removal failed'}
    return
}
if($InstallRelay){
    Write-Host "Installing TCP passthrough on $target port 28443"
    & $py -B "$root\mesh\relay.py" install
    if($LASTEXITCODE){throw 'Relay setup failed'}
}
& $py -B "$root\mesh\gateway.py"
if($LASTEXITCODE){throw 'Check the device center at http://127.0.0.1:19446/ before reopening.'}
