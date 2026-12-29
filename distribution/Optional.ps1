param([Parameter(Mandatory=$true)][ValidateSet('voice','memory','mobile')][string]$Component)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot\..").Path
$runtime=Join-Path $root 'runtime'
$lock=[IO.File]::Open("$runtime\install.lock",'OpenOrCreate','ReadWrite','None')
try {
  . "$PSScriptRoot\bootstrap.ps1"
  if ((Test-Path "$runtime\compact-base") -or (Test-Path "$runtime\tools\python\python.exe")) { Initialize-JarvisTools $runtime }
  if ($Component -eq 'mobile') {
    Write-Output 'J9:mobile'
    & "$root\setup-mobile.ps1" -PrepareOnly
  } elseif ($Component -eq 'voice') {
    & "$root\setup-streaming.ps1" -SkipMemory
  } else {
    & "$root\setup-streaming.ps1" -MemoryOnly
  }
} finally { $lock.Dispose() }
