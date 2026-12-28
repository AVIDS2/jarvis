param([switch]$Disable)
$ErrorActionPreference="Stop"
$folder=Join-Path $env:LOCALAPPDATA "JarvisMesh"
$key='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$name='JarvisMobileGateway'
if($Disable){
    Remove-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue
    if(Test-Path "$folder\auto.enabled"){Remove-Item -LiteralPath "$folder\auto.enabled"}
    if(Get-NetTCPConnection -State Listen -LocalPort 19446 -ErrorAction SilentlyContinue){
        New-Item "$folder\mobile.stop" -ItemType File -Force|Out-Null
    }
    return
}
$exe=(Resolve-Path "$PSScriptRoot\runtime\mobile-env\Scripts\pythonw.exe").Path
$entry=(Resolve-Path "$PSScriptRoot\mesh\gateway.py").Path
[IO.Directory]::CreateDirectory($folder)|Out-Null
if(!(Test-Path "$PSScriptRoot\runtime\mobile-env\mobile.ready")){throw "Install the mobile dependencies first."}
New-Item -Path "$folder\auto.enabled" -ItemType File -Force|Out-Null
New-ItemProperty -Path $key -Name $name -PropertyType String -Value ('"'+$exe+'" -B "'+$entry+'"') -Force |Out-Null
if(!(Get-NetTCPConnection -State Listen -LocalPort 19446 -ErrorAction SilentlyContinue)){
    if(Test-Path "$folder\mobile.stop"){Remove-Item -LiteralPath "$folder\mobile.stop"}
    Start-Process -FilePath $exe -ArgumentList @('-B',('"'+$entry+'"')) -WindowStyle Hidden -WorkingDirectory $PSScriptRoot
}
