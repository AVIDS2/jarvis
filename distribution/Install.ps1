param([switch]$SetupOnly, [switch]$LocalVoice)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$app = Join-Path $root "..\whispera\electron-app"
$marker = Join-Path $root "runtime\desktop-installed"
$envFile = Join-Path $root ".env"
if ($LocalVoice -and (!(Get-Command git -ErrorAction SilentlyContinue) -or !(Get-Command uv -ErrorAction SilentlyContinue))) {
  throw "Install Git and uv for --local-voice, or run without this option for MeloTTS."
}
if (!(Test-Path -LiteralPath $marker)) {
  Write-Host "Jarvis streams chat and memory extraction to DeepSeek. Speech and memory storage are local."
  Write-Host "The desktop agent has access to local tools. Use only on your own computer."
  if (!(Get-Command node -ErrorAction SilentlyContinue)) { throw "Install Node.js 22.19+ from nodejs.org" }
  node -e "const [a,b]=process.versions.node.split('.').map(Number); if(a<22||a===22&&b<19)process.exit(1)"
  if ($LASTEXITCODE) { throw "Install Node.js 22.19 or newer" }
  if (Get-Command py -ErrorAction SilentlyContinue) { py -3.11 --version }
  else { python -c "import sys; assert sys.version_info[:2] == (3,11)" }
  if ($LASTEXITCODE) { throw "Install Python 3.11 x64 from python.org" }
  foreach ($dir in @((Join-Path $root "agent-bridge"), $app, (Join-Path $app "renderer-react"))) {
    Push-Location $dir
    try {
      npm.cmd ci --no-audit --no-fund --prefer-offline
      if ($LASTEXITCODE) { throw "npm ci failed in $dir" }
    } finally { Pop-Location }
  }
  & (Join-Path $root "setup-streaming.ps1")
  if (!(Test-Path (Join-Path $app "renderer-react\dist\index.html"))) { throw "Missing renderer" }
  New-Item -ItemType File -Path $marker -Force | Out-Null
}
if ($LocalVoice) {
  & (Join-Path $root "setup-local-voice.ps1")
}
if ($SetupOnly) { return }
if (!(Test-Path $envFile)) {
  $lines = @("JARVIS_PORT=3030", "JARVIS_ASSISTANT_NAME=Jarvis", "JARVIS_VOICE_PROFILE=streaming")
  if (!$env:DEEPSEEK_API_KEY) {
    $key = Read-Host "DeepSeek API key (saved locally in jarvis\.env)" -AsSecureString
    $plain = [System.Net.NetworkCredential]::new("", $key).Password.Trim()
    if (!$plain -or $plain -match "\s") { throw "Missing or invalid key" }
    $lines += "DEEPSEEK_API_KEY=$plain"
  }
  [IO.File]::WriteAllLines($envFile, [string[]]$lines, [Text.UTF8Encoding]::new($false))
}
& (Join-Path $root "run.ps1")
