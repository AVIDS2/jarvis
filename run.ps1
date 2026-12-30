param(
  [ValidateSet("web", "legacy", "react")]
  [string]$Ui = "react",
  [switch]$BridgeOnly
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$compact=Test-Path "$root\runtime\compact-base"
if ($compact -or (Test-Path "$root\runtime\tools\python\python.exe")) {
  . "$root\distribution\bootstrap.ps1"
  Initialize-JarvisTools "$root\runtime" -NodeOnly:$compact
}
if (Test-Path "$root\runtime\desktop.key") {
  # Welcome.cs stores DPAPI-protected UTF-16 as hex. Avoid importing the
  # PowerShell Security module again in the nested Windows launcher.
  Add-Type -AssemblyName System.Security
  $hex = [IO.File]::ReadAllText("$root\runtime\desktop.key").Trim()
  if ($hex -notmatch '^(?:[0-9a-fA-F]{2})+$') { throw 'Invalid desktop key format' }
  $bytes = [byte[]]::new($hex.Length / 2)
  for ($i=0; $i -lt $bytes.Length; $i++) { $bytes[$i]=[Convert]::ToByte($hex.Substring($i*2,2),16) }
  $plain = [Security.Cryptography.ProtectedData]::Unprotect($bytes,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
  try { $env:DEEPSEEK_API_KEY = [Text.Encoding]::Unicode.GetString($plain) }
  finally { [Array]::Clear($plain,0,$plain.Length) }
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
if ($Ui -ne "react" -and !$compact -and !(Test-Path $env:PYTHON)) {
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
  # Overlap the first semantic lookup initialization with desktop startup.
  # Gateway-only mode remains light until a desktop or voice client attaches.
  if (!$BridgeOnly -and !$env:JARVIS_MEMORY_PREWARM) { $env:JARVIS_MEMORY_PREWARM = '1' }
  $bridgeProcess = Start-Process node -ArgumentList @("--optimize-for-size","--max-semi-space-size=2","bridge.mjs") -WorkingDirectory (Join-Path $root "agent-bridge") -WindowStyle Hidden -PassThru
  # Do not race the renderer's first session list on a cold Pi startup.
  $deadline = [DateTime]::UtcNow.AddSeconds(20)
  while (-not $bridgeProcess.HasExited -and [DateTime]::UtcNow -lt $deadline) {
    try {
      $health = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$bridgePort/health" -TimeoutSec 1 -ErrorAction Stop
      if ($health.StatusCode -eq 200) { break }
    } catch { Start-Sleep -Milliseconds 120 }
  }
}

if ($BridgeOnly) {
  $state = Invoke-RestMethod -Uri "http://127.0.0.1:$bridgePort/health" -TimeoutSec 3
  if (!$state.ok) { throw "Pi bridge unavailable" }
  return
}
if ($bridgeReady) {
  # The bridge may have been running headlessly for hours.
  try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$bridgePort/v1/memory/prepare" -Headers @{'X-Qilo-Desktop'='1'} -TimeoutSec 1 | Out-Null
  } catch { Write-Verbose 'Memory will warm on window focus' }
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
    $env:QILO_NODE=(Get-Command node.exe -ErrorAction Stop).Source
    $desktop="$root\runtime\qilo-desktop.exe"
    if (!(Test-Path -LiteralPath $desktop)) {
      & "$root\distribution\Build-Desktop.ps1"
    }
    if (!(Test-Path "$root\runtime\desktop-ui.json") -and (Test-Path "$env:APPDATA\Whispera\Local Storage\leveldb")) {
      foreach ($old in @("$root\runtime\electron\electron.exe",".\node_modules\electron\dist\electron.exe")) {
        if (Test-Path -LiteralPath $old) {
          $importer=Start-Process -FilePath (Resolve-Path $old).Path -ArgumentList 'scripts/migrate-ui.cjs' -WorkingDirectory (Get-Location).Path -WindowStyle Hidden -PassThru
          if (!$importer.WaitForExit(15000) -or $importer.ExitCode) { Write-Warning 'Could not import old UI preferences. Original profile retained.' }
          break
        }
      }
    }
    & $desktop
  } else {
    npm.cmd run start:legacy
  }
} finally {
  Pop-Location
  Stop-StartedWebServer
}
