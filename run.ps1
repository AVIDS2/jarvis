param(
  [ValidateSet("web", "legacy", "react")]
  [string]$Ui = "react"
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$compact=Test-Path "$root\runtime\compact-base"
if ($compact -or (Test-Path "$root\runtime\tools\python\python.exe")) {
  . "$root\distribution\bootstrap.ps1"
  Initialize-JarvisTools "$root\runtime" -NodeOnly:$compact
}
if (Test-Path "$root\runtime\desktop.key") {
  $secret = Get-Content "$root\runtime\desktop.key" -Raw | ConvertTo-SecureString
  $env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
}

Get-Content (Join-Path $root ".env") -Encoding utf8 | ForEach-Object {
  if ($_ -match '^\s*([A-Z0-9_]+)=(.*)$') {
    [Environment]::SetEnvironmentVariable($matches[1], $matches[2].Trim(), "Process")
  }
}

# .env is the single source of truth for ports. Never clobber a value the
# operator set there: the supervisor reads the same .env, so forcing a default
# here would make it probe a port nothing binds and relaunch a healthy stack.
$resolvedBridgePort = if ($env:JARVIS_PORT) { $env:JARVIS_PORT } else { "3030" }
$env:JARVIS_PORT = $resolvedBridgePort
$env:MINIMIND_JARVIS_BRIDGE_URL = "http://127.0.0.1:$resolvedBridgePort"
if (!$env:JARVIS_MODEL -or $env:JARVIS_MODEL -eq "mimo-v2.5") { $env:JARVIS_MODEL = "mimo-v2.6-flash" }
if ($env:JARVIS_MODEL -eq "mimo-v2.5-pro") { $env:JARVIS_MODEL = "mimo-v2.6-pro" }
if (!$env:JARVIS_VOICE_PROFILE -and (Test-Path (Join-Path $root "runtime/streaming.enabled"))) {
  $env:JARVIS_VOICE_PROFILE = "streaming"
}
if ($env:JARVIS_VOICE_PROFILE -eq "streaming") {
  if (($env:JARVIS_ALLOW_CLOUD_TTS -ne "1" -or !$env:JARVIS_STREAMING_TTS) -and (Test-Path (Join-Path $root "runtime/melo.enabled"))) {
    $env:JARVIS_STREAMING_TTS = "melo"
  }
  $env:JARVIS_MODEL = if ($env:JARVIS_STREAMING_MODEL) { $env:JARVIS_STREAMING_MODEL } else { "deepseek-flash" }
}
if ($env:JARVIS_MODEL) { $env:MINIMIND_JARVIS_BRIDGE_MODEL = $env:JARVIS_MODEL }
if (-not $env:MINIMIND_BACKEND_HTTP_BASE) { $env:MINIMIND_BACKEND_HTTP_BASE = "http://127.0.0.1:8111" }
if (-not $env:MINIMIND_BACKEND_WS_URL) { $env:MINIMIND_BACKEND_WS_URL = "ws://127.0.0.1:8111/ws/realtime" }
$env:MINIMIND_ASR_MODE = "cloud"
$env:MINIMIND_TTS_MODE = "cloud"
$env:MINIMIND_MEMORY_ENABLED = "0"
$env:PYTHON = Join-Path $root ".venv\Scripts\python.exe"
$voicePython = Join-Path $root "runtime\pipecat-env\Scripts\python.exe"
if (Test-Path $voicePython) { $env:PYTHON = $voicePython; $env:MINIMIND_PYTHON = $voicePython }
$webRoot = Join-Path $root "..\pi-web"
$webUrl = "http://127.0.0.1:30141/"

if (!(Test-Path $voicePython) -and (Test-Path "$root\runtime\mobile-env\Scripts\python.exe")) {
  $env:PYTHON="$root\runtime\mobile-env\Scripts\python.exe"
  $env:MINIMIND_PYTHON=$env:PYTHON
}
if (!$compact -and !(Test-Path $env:PYTHON)) {
  throw "Cloud Python environment is missing. Run: python -m venv jarvis/.venv; jarvis/.venv/Scripts/python -m pip install -r jarvis/requirements-cloud.txt"
}

$bridgePort = [int]$env:JARVIS_PORT
$bridgeReady = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $bridgePort -State Listen -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath "$root\runtime\storage.json") {
  if (!$bridgeReady) {
    & node "$root\distribution\storage.cjs"
    if ($LASTEXITCODE) { throw 'Qilo data drive unavailable' }
  }
  $storage=(Get-Content -LiteralPath "$root\runtime\storage.json" -Encoding UTF8 -Raw | ConvertFrom-Json).active
  if (!(Test-Path -LiteralPath $storage -PathType Container)) { throw 'Qilo data drive unavailable' }
  $env:QILO_STORAGE=$storage
  $env:JARVIS_DATA_ROOT=$storage
  $env:JARVIS_ASR_DIR=Join-Path $storage "asr-stream"
  $env:JARVIS_FINAL_ASR_DIR=Join-Path $storage "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
  $env:JARVIS_MELO_DIR=Join-Path $storage "vits-melo-tts-zh_en"
}
if (-not $bridgeReady) {
  $bridgeProcess = Start-Process node -ArgumentList "bridge.mjs" -WorkingDirectory (Join-Path $root "agent-bridge") -WindowStyle Hidden -PassThru
  # Do not race the renderer's first session list on a cold Pi startup.
  $deadline = [DateTime]::UtcNow.AddSeconds(20)
  while (-not $bridgeProcess.HasExited -and [DateTime]::UtcNow -lt $deadline) {
    try {
      $health = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$bridgePort/health" -TimeoutSec 1 -ErrorAction Stop
      if ($health.StatusCode -eq 200) { break }
    } catch { Start-Sleep -Milliseconds 120 }
  }
}

$webServer = $null
function Stop-StartedWebServer {
  if ($webServer -and -not $webServer.HasExited) {
    & taskkill.exe /PID $webServer.Id /T /F | Out-Null
  }
}
if ($Ui -eq "web") {
  Remove-Item Env:JARVIS_DISABLE_GPU -ErrorAction SilentlyContinue
  if (-not (Test-Path $webRoot)) {
    throw "pi-web is missing: $webRoot"
  }
  try {
    $webReady = Invoke-WebRequest -UseBasicParsing -Uri $webUrl -TimeoutSec 2 -ErrorAction SilentlyContinue
  } catch {
    $webReady = $null
  }
  if (-not $webReady) {
    $npmCommand = (Get-Command npm.cmd -ErrorAction Stop).Source
    $webServer = Start-Process -FilePath $npmCommand -ArgumentList @("run", "dev") -WorkingDirectory $webRoot -WindowStyle Hidden -PassThru
    $deadline = (Get-Date).AddSeconds(45)
    do {
      Start-Sleep -Milliseconds 500
      try {
        $webReady = Invoke-WebRequest -UseBasicParsing -Uri $webUrl -TimeoutSec 2 -ErrorAction Stop
      } catch {
        $webReady = $null
      }
    } while (-not $webReady -and (Get-Date) -lt $deadline)
    if (-not $webReady) {
      Stop-StartedWebServer
      throw "pi-web did not become ready at $webUrl"
    }
  }
  $env:JARVIS_WEB_URL = $webUrl
} else {
  Remove-Item Env:JARVIS_WEB_URL -ErrorAction SilentlyContinue
  if ($Ui -eq "react") {
    $env:JARVIS_RENDERER = "react"
  } else {
    Remove-Item Env:JARVIS_RENDERER -ErrorAction SilentlyContinue
  }
  # Native voice mode uses software composition to avoid Windows Chromium
  # GPU black frames; the audio/agent services remain separate processes.
  $env:JARVIS_DISABLE_GPU = "1"
}

Push-Location (Join-Path $root "..\whispera\electron-app")
try {
  if ($Ui -eq "react") {
    if ($compact) {
      & "$root\runtime\electron\electron.exe" "$root\..\whispera\electron-app"
    } else { npm.cmd run start:react }
  } else {
    npm start
  }
} finally {
  Pop-Location
  Stop-StartedWebServer
}
