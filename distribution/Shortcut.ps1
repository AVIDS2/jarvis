$ErrorActionPreference='Stop'
$folder=(Resolve-Path "$PSScriptRoot\..\..").Path
$desktop=[Environment]::GetFolderPath('DesktopDirectory')
$path=Join-Path $desktop 'Qilo 0.9.lnk'
& {
  $link=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
  $link.TargetPath=Join-Path $folder 'Qilo.exe'
  $link.WorkingDirectory=$folder
  $link.Save()
}
