# App-scoped tools. No PATH changes outside this process and no machine-wide MSI.
function Get-JarvisArchive([string]$Url,[string]$File,[string]$Hash) {
  if ((Test-Path -LiteralPath $File) -and (Get-FileHash -LiteralPath $File).Hash -eq $Hash) { return }
  $part = "$File.part"
  for ($attempt=0; $attempt -lt 3; $attempt++) {
    $resume = @()
    if (Test-Path -LiteralPath $part) { $resume = @('--continue-at','-') }
    $params = @('--fail','--silent','--show-error','--location','--proto','=https','--proto-redir','=https','--connect-timeout','20','--speed-time','45','--speed-limit','512','--max-time','1800') + $resume + @('--output',('"'+$part+'"'),$Url)
    $job = Start-Process "$env:SystemRoot\System32\curl.exe" -WindowStyle Hidden -ArgumentList $params -PassThru
    while (!$job.WaitForExit(750)) {
      if (Test-Path -LiteralPath $part) { Write-Output ('J9:bytes:{0}   {1:N1} MB' -f [IO.Path]::GetFileName($File),([IO.FileInfo]::new($part).Length/1MB)) }
    }
    $code=$job.ExitCode
    if ((Test-Path -LiteralPath $part) -and (Get-FileHash -LiteralPath $part).Hash -eq $Hash) {
      Move-Item -LiteralPath $part -Destination $File -Force
      return
    }
    if ($code -in 0,33,36) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
  }
  throw "Download or SHA-256 verification failed for $(Split-Path -Leaf $File)"
}
function Initialize-JarvisTools([string]$Directory,[switch]$NodeOnly) {
  $cache = Join-Path $Directory 'download-cache'
  if ($env:QILO_STORAGE) { $cache=Join-Path $env:QILO_STORAGE 'download-cache' }
  [IO.Directory]::CreateDirectory("$cache\tmp") | Out-Null
  $env:TEMP=$env:TMP="$cache\tmp"
  $env:PIP_CACHE_DIR="$cache\pip"
  $env:npm_config_cache="$cache\npm"
  $env:ELECTRON_CACHE="$cache\electron"
  $env:HF_HOME="$cache\hf"
  $env:UV_CACHE_DIR="$cache\uv"
  $tools = Join-Path $Directory 'tools'
  [IO.Directory]::CreateDirectory($tools) | Out-Null
  $node = 'node-v24.11.0-win-x64'
  $pyUrl='https://github.com/astral-sh/python-build-standalone/releases/download/20251031/cpython-3.11.14%2B20251031-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
  foreach ($item in @(
    @{name=$node; archive='node.zip'; url="https://nodejs.org/dist/v24.11.0/$node.zip"; hash='1054540bce22b54ec7e50ebc078ec5d090700a77657607a58f6a64df21f49fdd'},
    @{name='python'; archive='py311.tgz'; url=$pyUrl; hash='4109dfc4a4a76260c8b71343c2557db6405544edf23d890349b605771423d729'}
  )) {
    if ($NodeOnly -and $item.name -eq 'python') { continue }
    $target = Join-Path $tools $item.name
    if (Test-Path -LiteralPath $target) { continue }
    $file = Join-Path $tools $item.archive
    $previous = Join-Path $env:LOCALAPPDATA ("JarvisVoice\0.9.0\jarvis\runtime\tools\"+$item.archive)
    if (!(Test-Path -LiteralPath $file) -and (Test-Path -LiteralPath $previous) -and (Get-FileHash -LiteralPath $previous).Hash -eq $item.hash) {
      Copy-Item -LiteralPath $previous -Destination $file
    }
    Get-JarvisArchive $item.url $file $item.hash
    $stage=Join-Path $tools ([guid]::NewGuid().ToString())
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    & "$env:SystemRoot\System32\tar.exe" -xf $file -C $stage
    if ($LASTEXITCODE) { throw 'Could not unpack application tools' }
    [IO.Directory]::Move((Join-Path $stage $item.name),$target)
    [IO.Directory]::Delete($stage)
  }
  $env:PATH="$tools\$node;$tools\python;$env:PATH"
  $env:JARVIS_BOOTSTRAP_PY="$tools\python\python.exe"
  $env:PYTHONNOUSERSITE='1'
  $env:PYTHONUTF8='1'
  $env:PIP_DISABLE_PIP_VERSION_CHECK='1'
  $env:PIP_RETRIES='4'
  $env:PIP_DEFAULT_TIMEOUT='90'
  Remove-Item Env:PYTHONHOME, Env:PYTHONPATH, Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
  if (!(Test-Path "$tools\$node\node.exe") -or (!$NodeOnly -and !(Test-Path $env:JARVIS_BOOTSTRAP_PY))) { throw 'Missing portable runtime' }
}
