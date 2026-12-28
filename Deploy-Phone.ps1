param([Parameter(Mandatory=$true)][ipaddress]$Address)
$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot 'runtime\mobile-env\Scripts\python.exe'
if(!(Test-Path $python)){throw 'Install Jarvis first.'}
Write-Host "This installs two services on root@$Address, exposes TCP 28443/28445 and sends your DeepSeek credential there via SSH."
if((Read-Host 'Type DEPLOY to confirm') -cne 'DEPLOY'){return}
$old=$env:DEEPSEEK_API_KEY
try{
  if(!$old){
    if(Test-Path "$PSScriptRoot\runtime\desktop.key"){
      $key=Get-Content "$PSScriptRoot\runtime\desktop.key" -Raw|ConvertTo-SecureString
    }else{$key=Read-Host 'DeepSeek API key for this server' -AsSecureString}
    $env:DEEPSEEK_API_KEY=[System.Net.NetworkCredential]::new('',$key).Password
  }
  & $python -B "$PSScriptRoot\mesh\provision.py" $Address.IPAddressToString
  if($LASTEXITCODE){throw 'Check trusted SSH key access, physical network route, and service ports.'}
}finally{$env:DEEPSEEK_API_KEY=$old}
