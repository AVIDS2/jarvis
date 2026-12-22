[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
$runtime = Join-Path $PSScriptRoot "runtime"
$envDir = Join-Path $runtime "pipecat-env"
$python = Join-Path $envDir "Scripts\python.exe"
if (!(Test-Path $python)) {
  $bootstrap = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
  if (!(Test-Path $bootstrap)) { $bootstrap = "python" }
  & $bootstrap -m venv $envDir
  if ($LASTEXITCODE) { throw "Python 3.11 virtual environment creation failed" }
}
$requirements = Join-Path $PSScriptRoot "requirements-cloud.txt"
if (Get-Command uv -ErrorAction SilentlyContinue) {
  uv pip install --python $python -r $requirements
} else {
  & $python -m pip install -r $requirements
}
if ($LASTEXITCODE) { throw "Voice dependencies failed to install" }
$model = "sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05"
$asr = Join-Path $runtime "asr-stream"
if (!(Test-Path $asr)) {
  $archive = Join-Path $runtime "$model.tar.bz2"
  if (!(Test-Path $archive)) {
    Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$model.tar.bz2" -OutFile $archive
  }
  if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne "bdf2c0f2474d34bf479871b0f298c74a6f6bf15f24a492dc5401aa3041811915") {
    throw "ASR archive checksum mismatch. Check the downloaded archive before retrying."
  }
  $stage = Join-Path $runtime ([guid]::NewGuid().ToString())
  New-Item -ItemType Directory -Path $stage | Out-Null
  tar -xjf $archive -C $stage --strip-components 1
  if ($LASTEXITCODE) { throw "Cannot unpack ASR" }
  Rename-Item -LiteralPath $stage -NewName "asr-stream"
}
Push-Location (Join-Path $PSScriptRoot "..\whispera")
try {
  & $python -c "from realtime.streaming_voice import StreamingRecognizer; from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3; LocalSmartTurnAnalyzerV3(sample_rate=16000); StreamingRecognizer().warmup()"
  if ($LASTEXITCODE) { throw "Voice model check failed" }
  Push-Location electron-app
  try {
    npm run build:react
    if ($LASTEXITCODE) { throw "Renderer build failed" }
  } finally { Pop-Location }
} finally { Pop-Location }
$marker = Join-Path $runtime "streaming.enabled"
if (!(Test-Path $marker)) { New-Item -ItemType File -Path $marker | Out-Null }
Write-Output "Streaming profile ready. Start with run.ps1."
