param([switch]$VerifyOnly)
$ErrorActionPreference = "Stop"
$lab = Join-Path $PSScriptRoot "runtime/voice-lab"
$python = Join-Path $lab "env/Scripts/python.exe"
$repos = @{
    'OpenMOSS/MOSS-TTS-Nano' = 'dc75ef90620157bc73cd2950614c79b4eba3ee01'
    'ASLP-lab/M5-TTS' = '7b82cece14214243c444ae857260b60f41c169b7'
    'Laurtiv27/pocket-tts-zh-train' = '6005ca0139334ee9db2ed74d9e28a06457e2e8cd'
}
if (!$VerifyOnly) {
    New-Item -ItemType Directory -Force -Path $lab | Out-Null
    if (!(Test-Path $python)) {
        uv venv --python 3.11 (Join-Path $lab 'env')
        if ($LASTEXITCODE) { throw "Voice environment creation failed" }
    }
    uv pip install --python $python --torch-backend cpu -r (Join-Path $PSScriptRoot 'requirements-voice-lab.txt')
    if ($LASTEXITCODE) { throw "Local voice dependencies unavailable" }
}
foreach ($repo in $repos.Keys) {
    $dir = Join-Path $lab ($repo.Split('/')[1])
    if (!(Test-Path $dir) -and !$VerifyOnly) {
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
if ($VerifyOnly) { $extra += "--verify" }
& $python -B $source turn moss codec m5 pocket mimi @extra
if ($LASTEXITCODE) { throw "Model verification failed" }
& $python -B -c "import numpy, onnxruntime, torch, sentencepiece, tokenizers, scipy, safetensors, pypinyin"
if ($LASTEXITCODE) { throw "Voice imports failed" }
& $python -B (Join-Path $PSScriptRoot 'scripts/build-moss-prefix.py') --int8 @extra
if ($LASTEXITCODE) { throw "Could not build MOSS streaming graph" }
foreach ($provider in 'turn','moss','m5','pocket') {
    $marker = Join-Path $lab "$provider.ready"
    if (!$VerifyOnly) { Set-Content -LiteralPath $marker -Value "1" -Encoding ascii }
    elseif (!(Test-Path $marker)) { throw "Missing $provider marker. Run setup-local-voice.ps1" }
}
if (!$VerifyOnly) {
    $speech = Join-Path $PSScriptRoot "runtime/speech.json"
    if (!(Test-Path $speech)) {
        [IO.File]::WriteAllText($speech,'{"engine":"moss","style":"natural","mode":"auto"}')
    }
}
Write-Output "Verified local TTS and duplex controller"
