param([Parameter(Mandatory=$true)][ipaddress]$Target)
$ErrorActionPreference = 'Stop'
$physical = @(Get-NetAdapter -Physical | Where-Object Status -eq 'Up' |
    Select-Object -ExpandProperty ifIndex)
$sources = Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred |
    Where-Object { $_.InterfaceIndex -in $physical -and !$_.SkipAsSource }
$interfaces = Get-NetIPInterface -AddressFamily IPv4 |
    Where-Object { $_.InterfaceIndex -in $physical -and $_.WeakHostSend -eq 'Disabled' }

# Check the route for a source-bound socket, not the machine-wide default (often TUN).
$routes = foreach ($iface in $interfaces) {
    foreach ($src in $sources) {
        if ($src.InterfaceIndex -ne $iface.InterfaceIndex) { continue }
        $path = Find-NetRoute -LocalIPAddress $src.IPAddress -RemoteIPAddress $Target.IPAddressToString -ErrorAction SilentlyContinue
        foreach ($hop in $path) {
            if ($hop.NextHop -and $hop.InterfaceIndex -eq $iface.InterfaceIndex) {
                [pscustomobject]@{
                    Source = $src.IPAddress
                    Cost = [int]$iface.InterfaceMetric + [int]$hop.RouteMetric
                }
            }
        }
    }
}
ConvertTo-Json -Compress -InputObject @($routes)
