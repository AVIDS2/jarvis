param([switch]$SetupOnly, [switch]$LocalVoice)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$app = Join-Path $root '..\whispera\electron-app'
$runtime = Join-Path $root 'runtime'
$marker = Join-Path $runtime 'desktop-installed'
$envFile = Join-Path $root '.env'
. "$PSScriptRoot\bootstrap.ps1"
[IO.Directory]::CreateDirectory($runtime) | Out-Null
$guard = [IO.File]::Open("$runtime\install.lock",'OpenOrCreate','ReadWrite','None')
try {
  Write-Output 'J9:tools'
  $compact=Test-Path "$runtime\compact-base"
  $bundledMobile=$compact -and (Test-Path "$runtime\tools\py311.tgz") -and !(Test-Path "$runtime\mobile-env\mobile.ready")
  Initialize-JarvisTools $runtime -NodeOnly:($compact -and !$LocalVoice -and !$bundledMobile)
  if ($bundledMobile) {
    Write-Output 'J9:mobile'
    & "$root\setup-mobile.ps1" -PrepareOnly
  }
  if (!(Test-Path $marker)) {
    if (!$compact) {
    foreach ($dir in @((Join-Path $root 'agent-bridge'))) {
      Write-Output 'J9:desktop'
      Push-Location $dir
      try {
        if (!(Test-Path 'node_modules\.jarvis-ready')) {
          npm.cmd ci --no-audit --no-fund --prefer-offline
          if ($LASTEXITCODE) { throw "npm ci failed in $dir" }
          New-Item -ItemType File 'node_modules\.jarvis-ready' -Force | Out-Null
        }
      } finally { Pop-Location }
    }
    Write-Output 'J9:mobile'
    & "$root\setup-mobile.ps1" -PrepareOnly
    }
    if (!(Test-Path (Join-Path $app 'renderer-react\dist\index.html'))) {
      Push-Location (Join-Path $app 'renderer-react')
      try {
        npm.cmd ci --no-audit --no-fund --prefer-offline
        if ($LASTEXITCODE) { throw 'Renderer dependencies failed' }
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Renderer build failed' }
      } finally { Pop-Location }
    }
    if (!(Test-Path (Join-Path $app 'renderer-react\dist\index.html'))) { throw 'Missing renderer' }
    Write-Output 'J9:upgrade'
    if (!$compact) {
    & $env:JARVIS_BOOTSTRAP_PY -B "$PSScriptRoot\migrate.py"
    if ($LASTEXITCODE) { throw 'Cannot verify profile migration' }
    }
    New-Item -ItemType File -Path $marker -Force | Out-Null
  }
  if ($LocalVoice) {
    & "$root\setup-streaming.ps1" -SkipMemory
    Write-Output 'J9:optional'
    & "$root\setup-local-voice.ps1"
  }
} finally { $guard.Dispose() }
if ($SetupOnly) { return }
if (!(Test-Path $envFile)) {
  if (!$env:DEEPSEEK_API_KEY -and !(Test-Path "$runtime\desktop.key")) {
    $key = Read-Host 'DeepSeek API key' -AsSecureString
    if ($key.Length -lt 8) { throw 'Missing API key' }
    ConvertFrom-SecureString $key | Set-Content -Path "$runtime\desktop.key" -Encoding Ascii -NoNewline
  }
  [IO.File]::WriteAllLines($envFile, [string[]]@('JARVIS_PORT=3030','JARVIS_ASSISTANT_NAME=Qilo','JARVIS_VOICE_PROFILE=streaming'), [Text.UTF8Encoding]::new($false))
}
if ((Test-Path "$runtime\mobile-env\mobile.ready") -and !(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 19446 -State Listen -ErrorAction SilentlyContinue)) {
  Start-Process -FilePath "$runtime\mobile-env\Scripts\pythonw.exe" -ArgumentList @('-B', ('"'+$root+'\mesh\gateway.py"')) -WorkingDirectory $root -WindowStyle Hidden
}
& "$root\run.ps1"
