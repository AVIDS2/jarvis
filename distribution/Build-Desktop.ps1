[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot\..").Path
Push-Location "$root\..\whispera\electron-app"
try {
  if (!(Test-Path 'renderer-react\node_modules\.bin\vite.cmd')) {
    npm.cmd --prefix renderer-react ci --no-audit --no-fund
    if ($LASTEXITCODE) { throw 'Renderer dependencies failed' }
  }
  npm.cmd --prefix renderer-react run build
  if ($LASTEXITCODE) { throw 'Renderer build failed' }
  cargo build --locked --release --manifest-path src-tauri/Cargo.toml --target-dir src-tauri/target
  if ($LASTEXITCODE) { throw 'Tauri build failed' }
  [IO.Directory]::CreateDirectory("$root\runtime")|Out-Null
  Copy-Item -LiteralPath "src-tauri\target\release\qilo-desktop.exe" -Destination "$root\runtime\qilo-desktop.exe" -Force
} finally { Pop-Location }
