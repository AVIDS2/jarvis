$ErrorActionPreference='Stop'
$folder=(Resolve-Path "$PSScriptRoot\..\..").Path
$desktop=[Environment]::GetFolderPath('DesktopDirectory')
$path=Join-Path $desktop 'Jarvis 0.9.lnk'
if(!(Test-Path -LiteralPath $path)){
  $link=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
  $link.TargetPath=Join-Path $folder 'Jarvis.exe'
  $link.WorkingDirectory=$folder
  $link.Save()
}
