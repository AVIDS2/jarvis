param([switch]$Cpu, [switch]$VerifyOnly)
$ErrorActionPreference = "Stop"
$root = Join-Path $PSScriptRoot "runtime"
$repo = Join-Path $root "cosy-src"
$venv = Join-Path $root $(if ($Cpu) { "cosy-cpu" } else { "cosy-env" })
$model = Join-Path $root "cosy-model"
$revision = "29e01c4e8d000f4bcd70751be16fa94bf3d85a18"
$commit = "06becc8476ae40d1cb9afe8143e7311e650a301c"
$python = Join-Path $venv "Scripts/python.exe"
if (!$VerifyOnly) {
    if (!(Test-Path $repo)) {
        git clone --filter=blob:none https://github.com/QwenAudio/CosyVoice.git $repo
        if ($LASTEXITCODE) { throw "Cannot fetch CosyVoice" }
        git -C $repo checkout --detach $commit
        if ($LASTEXITCODE) { throw "Cannot select CosyVoice revision" }
        git -C $repo submodule update --init --recursive --depth 1
        if ($LASTEXITCODE) { throw "Matcha-TTS unavailable" }
    }
    if (!(Test-Path $python)) {
        uv venv --python 3.11 $venv
        if ($LASTEXITCODE) { throw "Cannot create isolated environment" }
    }
    $backend = if ($Cpu) { "cpu" } else { "cu121" }
    uv pip install --python $python --torch-backend $backend -r (Join-Path $PSScriptRoot "requirements-cosy.txt")
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
}
if ((git -C $repo rev-parse HEAD) -ne $commit) { throw "Unexpected checkout in $repo" }
# Upstream's initial text gate assumes the only prefix is SOS. With the
# v3 instruction prefix and no prompt audio tokens, this allows decoding
# BEFORE any user text has entered the language model. Keep the initial
# 5-token gate for instruct2 as well. Only touch our pinned runtime clone.
$decoder = Join-Path $repo 'cosyvoice/llm/llm.py'
$before = 'len(out_tokens) == 0 and lm_input.size(1) == 1'
$after = 'len(out_tokens) == 0 and (lm_input.size(1) == 1 or prompt_speech_token_len.item() == 0)'
$sourceCode = [IO.File]::ReadAllText($decoder)
if ($sourceCode.Contains($before) -and !$VerifyOnly) {
    [IO.File]::WriteAllText($decoder, $sourceCode.Replace($before, $after))
} elseif (!$sourceCode.Contains($after)) {
    throw "Missing CosyVoice v3 initial text gate. Run setup without -VerifyOnly."
}
$weights = @{
    'CosyVoice-BlankEN/model.safetensors' = '130282af0dfa9fe5840737cc49a0d339d06075f83c5a315c3372c9a0740d0b96'
    'flow.pt' = 'a6fab32a7825e5b0bc855ddd948f8db9370b0a786fbc249caa4595e95b608e4b'
    'llm.pt' = '69f43bd545131c30e98947fb360ea8b4dc9916d8e83dded7757c7ea4f5a24970'
    'speech_tokenizer_v3.onnx' = '23236a74175dbdda47afc66dbadd5bcb41303c467a57c261cb8539ad9db9208d'
    'campplus.onnx' = 'a6ac6a63997761ae2997373e2ee1c47040854b4b759ea41ec48e4e42df0f4d73'
    'cosyvoice3.yaml' = 'f5a6b2c6f05139d0f18861a1fe506f751e787026b77c05f7e8fef9f8a4405965'
    'hift.pt' = 'b279d7641eb97ae55b3b540cfba4f953c26492a2df758328a89a4d007ab87a65'
    'CosyVoice-BlankEN/config.json' = '168aa1bd401abc3bc262ba15ba4e499627a8b4e006e9d050b47c22de20660185'
    'CosyVoice-BlankEN/generation_config.json' = 'e558847a8b4402616f1273797b015104dc266fe4b520056fca88823ba8f8ebe6'
    'CosyVoice-BlankEN/merges.txt' = 'ac8ff86a72bee70828fbc1119bc4398c6f3a9a6e490d7b0dbe917be025478bd0'
    'CosyVoice-BlankEN/tokenizer_config.json' = '482bd979881423375ca5414e4e0d94cd7c5349dbb17fffd46b4d36d71e62a1bc'
    'CosyVoice-BlankEN/vocab.json' = 'ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910'
}
foreach ($file in $weights.Keys) {
    $dest = Join-Path $model $file
    if ((Test-Path $dest) -and (Get-FileHash $dest).Hash -eq $weights[$file]) { continue }
    if ($VerifyOnly) { throw "Missing or invalid $file" }
    curl.exe -fsSL --create-dirs -C - --retry 3 -o "$dest.partial" "https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512/resolve/$revision/$file"
    if ($LASTEXITCODE -or (Get-FileHash "$dest.partial").Hash -ne $weights[$file]) { throw "Check download $file" }
    Move-Item -LiteralPath "$dest.partial" -Destination $dest -Force
}
if (!(Test-Path $python)) { throw "No CosyVoice interpreter" }
& $python -B -c "import torch,torchaudio,onnxruntime,transformers,whisper"
if ($LASTEXITCODE) { throw "Missing voice dependencies" }
# The pinned YAML also instantiates a training-only GAN and parquet/F0 dataset
# loaders. Create an inference view; keep the original model and checksums intact.
$view = Join-Path $root "cosy-inference"
New-Item -ItemType Directory -Force (Join-Path $view 'CosyVoice-BlankEN') | Out-Null
foreach ($name in $weights.Keys) {
    if ($name -eq 'cosyvoice3.yaml') { continue }
    $file = Join-Path $view $name
    $source = Join-Path $model $name
    if (!(Test-Path $file)) {
        New-Item -ItemType HardLink -Path $file -Target $source | Out-Null
    } elseif ((Get-FileHash $file).Hash -ne $weights[$name]) { throw "Invalid existing model view $name" }
}
$config = Get-Content (Join-Path $model 'cosyvoice3.yaml') -Raw
$config = $config -replace '(?ms)^# gan related module.*?(?=^get_tokenizer:)', ''
$config = $config -replace '(?ms)^tokenize:.*?(?=^feat_extractor:)', ''
$config = $config -replace '(?ms)^compute_fbank:.*$', ''
[IO.File]::WriteAllText((Join-Path $view "cosyvoice3.yaml"), $config)
Set-Content -LiteralPath (Join-Path $model ".verified") -Value (Split-Path $venv -Leaf) -Encoding ascii
Write-Output "CosyVoice 3 model checks passed."
