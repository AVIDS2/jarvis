param([switch]$VerifyOnly, [switch]$IncludeM5, [switch]$IncludePocket, [switch]$TurnOnly,
      [switch]$KeepFullTurn, [switch]$KeepTorchSDK, [switch]$CompactExisting)
$ErrorActionPreference = "Stop"
if ($VerifyOnly -and $CompactExisting) { throw "Choose verification or compaction" }
if ($env:JARVIS_TURN_PRECISION -eq 'fp32') { $KeepFullTurn = $true }
$lab = Join-Path $PSScriptRoot "runtime/voice-lab"
$python = Join-Path $lab "env/Scripts/python.exe"
$repos = @{
    'OpenMOSS/MOSS-TTS-Nano' = 'dc75ef90620157bc73cd2950614c79b4eba3ee01'
}
$groups = @('turn','moss','codec')
$providers = @('turn','moss')
if ($TurnOnly) {
    $repos=@{}
    $groups=@('turn')
    $providers=@('turn')
}
if ($IncludeM5) {
    $repos['ASLP-lab/M5-TTS'] = '7b82cece14214243c444ae857260b60f41c169b7'
    $groups += 'm5'
    $providers += 'm5'
}
if ($IncludePocket) {
    $repos['Laurtiv27/pocket-tts-zh-train'] = '6005ca0139334ee9db2ed74d9e28a06457e2e8cd'
    $groups += @('pocket','mimi')
    $providers += 'pocket'
}
if (!$VerifyOnly -and !$CompactExisting) {
    New-Item -ItemType Directory -Force -Path $lab | Out-Null
    if (!(Test-Path $python)) {
        if ($env:JARVIS_BOOTSTRAP_PY) { & $env:JARVIS_BOOTSTRAP_PY -m venv (Join-Path $lab 'env') }
        else { uv venv --python 3.11 (Join-Path $lab 'env') }
        if ($LASTEXITCODE) { throw "Voice environment creation failed" }
    }
    $installOptions = @()
    if ($KeepTorchSDK) { $installOptions += @('--reinstall-package','torch') }
    $deps=if($TurnOnly){'requirements-turn.txt'}else{'requirements-voice-lab.txt'}
    if (!$env:JARVIS_BOOTSTRAP_PY -and (Get-Command uv -ErrorAction SilentlyContinue)) {
        uv pip install --python $python --torch-backend cpu @installOptions -r (Join-Path $PSScriptRoot $deps)
    } else {
        & $python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.5.1+cpu'
        if ($LASTEXITCODE) { throw "Torch CPU installation failed" }
        & $python -m pip install -r (Join-Path $PSScriptRoot $deps)
    }
    if ($LASTEXITCODE) { throw "Local voice dependencies unavailable" }
}
foreach ($repo in $repos.Keys) {
    $dir = Join-Path $lab ($repo.Split('/')[1])
    if (!(Test-Path $dir) -and !$VerifyOnly -and !$CompactExisting) {
        git clone --filter=blob:none --no-checkout "https://github.com/$repo.git" $dir
        if ($LASTEXITCODE) { throw "Cannot download $repo" }
        git -C $dir checkout --detach $repos[$repo]
        if ($LASTEXITCODE) { throw "Cannot check out $repo" }
    }
    if ((git -C $dir rev-parse HEAD) -ne $repos[$repo]) { throw "Wrong source revision in $dir" }
}
$env:PYTHONUTF8 = "1"
$source = Join-Path $PSScriptRoot 'scripts/fetch-voice-models.py'
$extra = @()
if ($VerifyOnly -or $CompactExisting) { $extra += "--verify" }
$fetch = @($extra)
if ($KeepFullTurn) { $fetch += "--full-turn" }
& $python -B $source @groups @fetch
if ($LASTEXITCODE) { throw "Model verification failed" }
if (!$TurnOnly) {
& $python -B -c "import numpy, onnxruntime, torch, sentencepiece, tokenizers, scipy, safetensors, pypinyin"
if ($LASTEXITCODE) { throw "Voice imports failed" }
& $python -B (Join-Path $PSScriptRoot 'scripts/build-moss-prefix.py') --int8 @extra
if ($LASTEXITCODE) { throw "Could not build MOSS streaming graph" }
}
$turn = Join-Path $PSScriptRoot '..\whispera\realtime\turn_worker.py'
if (!$VerifyOnly -or (Test-Path "$lab\duplex-v0\turn-int8-v1.safetensors")) {
    if (!$VerifyOnly) {
        & $python -B $turn --pack
        if ($LASTEXITCODE) { throw 'Could not pack turn model' }
    }
    & $python -B $turn --check-pack
    if ($LASTEXITCODE) { throw 'Compact model did not pass the inference check' }
}
if (!$VerifyOnly) {
    & "$PSScriptRoot\scripts\compact-voice.ps1" -KeepFullTurn:$KeepFullTurn -KeepTorchSDK:$KeepTorchSDK
    & $python -B -c "import torch; assert torch.ones(1).item() == 1"
    if ($LASTEXITCODE) { throw 'Torch runtime check failed' }
}
foreach ($provider in $providers) {
    $marker = Join-Path $lab "$provider.ready"
    if (!$VerifyOnly) { Set-Content -LiteralPath $marker -Value "1" -Encoding ascii }
    elseif (!(Test-Path $marker)) { throw "Missing $provider marker. Run setup-local-voice.ps1" }
}
if (!$VerifyOnly -and !$TurnOnly) {
    $speech = Join-Path $PSScriptRoot "runtime/speech.json"
    if (!(Test-Path $speech)) {
        [IO.File]::WriteAllText($speech,'{"engine":"moss","style":"natural","mode":"auto"}')
    }
}
Write-Output "Verified local TTS and duplex controller"
