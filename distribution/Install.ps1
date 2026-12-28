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
  if (!(Test-Path $marker) -and [IO.DriveInfo]::new([IO.Path]::GetPathRoot($runtime)).AvailableFreeSpace -lt 6GB) {
    throw 'J9:space'
  }
  Initialize-JarvisTools $runtime
  if (!(Test-Path $marker)) {
    foreach ($dir in @((Join-Path $root 'agent-bridge'), $app, (Join-Path $app 'renderer-react'))) {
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
    Write-Output 'J9:packages'
    & "$root\setup-streaming.ps1"
    if (!(Test-Path (Join-Path $app 'renderer-react\dist\index.html'))) { throw 'Missing renderer' }
    Write-Output 'J9:upgrade'
    & $env:JARVIS_BOOTSTRAP_PY -B "$PSScriptRoot\migrate.py"
    if ($LASTEXITCODE) { throw 'Cannot verify profile migration' }
    New-Item -ItemType File -Path $marker -Force | Out-Null
  }
  if ($LocalVoice) {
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
  [IO.File]::WriteAllLines($envFile, [string[]]@('JARVIS_PORT=3030','JARVIS_ASSISTANT_NAME=Jarvis','JARVIS_VOICE_PROFILE=streaming'), [Text.UTF8Encoding]::new($false))
}
if (!(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 19446 -State Listen -ErrorAction SilentlyContinue)) {
  Start-Process -FilePath "$runtime\mobile-env\Scripts\pythonw.exe" -ArgumentList @('-B', ('"'+$root+'\mesh\gateway.py"')) -WorkingDirectory $root -WindowStyle Hidden
}
& "$root\run.ps1"
