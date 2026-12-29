[CmdletBinding()]
param([switch]$CloudSpeech, [switch]$SkipMemory, [switch]$SkipRefine, [switch]$MemoryOnly)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
. "$PSScriptRoot\distribution\bootstrap.ps1"
$runtime = Join-Path $PSScriptRoot "runtime"
$modelRoot=if($env:QILO_STORAGE){$env:QILO_STORAGE}else{$runtime}
if (!$MemoryOnly) {
Write-Output 'J9:packages'
function Expand-VoiceModel($file, $modelName) {
  $stage=Join-Path $modelRoot ([guid]::NewGuid().ToString())
  [IO.Directory]::CreateDirectory($stage) | Out-Null
  tar -xjf $file -C $stage
  if ($LASTEXITCODE) { throw "Cannot unpack $modelName" }
  [IO.Directory]::Move((Join-Path $stage $modelName),(Join-Path $modelRoot $modelName))
}
$envDir = Join-Path $runtime "pipecat-env"
$python = Join-Path $envDir "Scripts\python.exe"
if (!(Test-Path $python)) {
  $bootstrap = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
  if ($env:JARVIS_BOOTSTRAP_PY) { & $env:JARVIS_BOOTSTRAP_PY -m venv $envDir }
  elseif (Test-Path $bootstrap) { & $bootstrap -m venv $envDir }
  elseif (Get-Command py -ErrorAction SilentlyContinue) { py -3.11 -m venv $envDir }
  else { python -m venv $envDir }
  if ($LASTEXITCODE) { throw "Python 3.11 virtual environment creation failed" }
}
$requirements = Join-Path $PSScriptRoot "requirements-cloud.txt"
if (!$env:JARVIS_BOOTSTRAP_PY -and (Get-Command uv -ErrorAction SilentlyContinue)) {
  uv pip install --python $python -r $requirements
} else {
  & $python -m pip install -r $requirements
}
if ($LASTEXITCODE) { throw "Voice dependencies failed to install" }
Write-Output 'J9:voice'
$model = "sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05"
$asr = Join-Path $modelRoot "asr-stream"
if (!(Test-Path $asr)) {
  $archive = Join-Path $modelRoot "$model.tar.bz2"
    Get-JarvisArchive "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$model.tar.bz2" $archive "bdf2c0f2474d34bf479871b0f298c74a6f6bf15f24a492dc5401aa3041811915"
  if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne "bdf2c0f2474d34bf479871b0f298c74a6f6bf15f24a492dc5401aa3041811915") {
    throw "ASR archive checksum mismatch. Check the downloaded archive before retrying."
  }
  $stage = Join-Path $modelRoot ([guid]::NewGuid().ToString())
  New-Item -ItemType Directory -Path $stage | Out-Null
  tar -xjf $archive -C $stage --strip-components 1
  if ($LASTEXITCODE) { throw "Cannot unpack ASR" }
  Rename-Item -LiteralPath $stage -NewName "asr-stream"
}
if (!$SkipRefine) {
  $final = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
  if (!(Test-Path (Join-Path $modelRoot "$final/model.int8.onnx"))) {
    $archive = Join-Path $modelRoot "$final.tar.bz2"
      Get-JarvisArchive "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$final.tar.bz2" $archive "7D1EFA2138A65B0B488DF37F8B89E3D91A60676E416F515B952358D83DFD347E"
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne "7D1EFA2138A65B0B488DF37F8B89E3D91A60676E416F515B952358D83DFD347E") {
      throw "SenseVoice archive checksum mismatch"
    }
    Expand-VoiceModel $archive $final
  }
}
if (!$CloudSpeech) {
  $name = "vits-melo-tts-zh_en"
  if (!(Test-Path (Join-Path $modelRoot "$name/model.onnx"))) {
    $archive = Join-Path $modelRoot "$name.tar.bz2"
      Get-JarvisArchive "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/$name.tar.bz2" $archive "826530766943389DAD1512371DB97997F51676922039268178105D79B5DB8217"
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne "826530766943389DAD1512371DB97997F51676922039268178105D79B5DB8217") {
      throw "MeloTTS archive checksum mismatch"
    }
    Expand-VoiceModel $archive $name
  }
}
}
if ($MemoryOnly) {
  $python=if($env:JARVIS_BOOTSTRAP_PY){$env:JARVIS_BOOTSTRAP_PY}else{'python'}
}
if (!$SkipMemory) {
  Write-Output 'J9:memory'
  $senseDir = Join-Path $runtime "sense-env"
  $sensePy = Join-Path $senseDir "Scripts/python.exe"
  if (!(Test-Path $sensePy)) { & $python -m venv $senseDir }
  $senseRequirements = Join-Path $PSScriptRoot "requirements-sense.txt"
  if (!$env:JARVIS_BOOTSTRAP_PY -and (Get-Command uv -ErrorAction SilentlyContinue)) {
    uv pip install --python $sensePy -r $senseRequirements
  } else { & $sensePy -m pip install -r $senseRequirements }
  if ($LASTEXITCODE) { throw "OCR installation failed" }
  & $sensePy -c "import rapidocr_onnxruntime, cv2, pypdfium2, pypdf"
  if ($LASTEXITCODE) { throw "OCR initialization failed" }
  $memDir = Join-Path $runtime "memory-env"
  $memPy = Join-Path $memDir "Scripts/python.exe"
  if (!(Test-Path $memPy)) { & $python -m venv $memDir }
  $memRequirements = Join-Path $PSScriptRoot "requirements-memory.txt"
  if (!$env:JARVIS_BOOTSTRAP_PY -and (Get-Command uv -ErrorAction SilentlyContinue)) {
    uv pip install --python $memPy -r $memRequirements
  } else { & $memPy -m pip install -r $memRequirements }
  if ($LASTEXITCODE) { throw "Local Mem0 installation failed" }
  $env:FASTEMBED_CACHE_PATH = Join-Path $modelRoot "embeddings"
  $env:HF_HUB_DISABLE_XET = "1"
  $env:HF_HUB_DISABLE_TELEMETRY = "1"
  & $memPy -c "from fastembed import TextEmbedding; assert len(next(TextEmbedding('BAAI/bge-small-zh-v1.5').embed('test'))) == 512"
  if ($LASTEXITCODE) { throw "Embedding model check failed" }
  New-Item -ItemType File -Force -Path (Join-Path $runtime "memory.enabled") | Out-Null
}
if ($MemoryOnly) { return }
Write-Output 'J9:check'
Push-Location (Join-Path $PSScriptRoot "..\whispera")
try {
  & $python -c "from realtime.backend_main import create_app; from realtime.streaming_voice import StreamingRecognizer; from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3; LocalSmartTurnAnalyzerV3(sample_rate=16000); StreamingRecognizer().warmup()"
  if ($LASTEXITCODE) { throw "Voice model check failed" }
  if (!$CloudSpeech) {
    & $python -c "from realtime.streaming_voice import LocalSpeech; LocalSpeech().warmup()"
    if ($LASTEXITCODE) { throw "MeloTTS check failed" }
    New-Item -ItemType File -Force -Path (Join-Path $runtime "melo.enabled") | Out-Null
  }
  if (!(Test-Path 'electron-app/renderer-react/dist/index.html')) {
  Push-Location electron-app
  try {
    npm.cmd run build:react
    if ($LASTEXITCODE) { throw "Renderer build failed" }
  } finally { Pop-Location }
  }
} finally { Pop-Location }
$marker = Join-Path $runtime "streaming.enabled"
if (!(Test-Path $marker)) { New-Item -ItemType File -Path $marker | Out-Null }
Write-Output "Streaming profile ready. Start with run.ps1."
