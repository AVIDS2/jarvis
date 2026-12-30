# Only the pinned Windows inference venv, never a global Python install.
param([switch]$KeepFullTurn, [switch]$KeepTorchSDK)
$ErrorActionPreference='Stop'
$lab=(Resolve-Path -LiteralPath "$PSScriptRoot\..\runtime\voice-lab").Path
function Get-VoiceArtifact([string]$relative) {
    $file=Get-Item -LiteralPath (Join-Path $lab $relative)
    if ($file.PSIsContainer -or !$file.FullName.StartsWith($lab+'\') -or $file.LinkType -eq 'SymbolicLink') { throw 'Invalid voice artifact' }
    for ($dir=$file.Directory; $dir; $dir=$dir.Parent) {
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Refusing to compact through a link'}
    }
    return $file
}
if (!$KeepFullTurn) {
    $weights=@{
        'controller'='b3db116d71d645410abaa5357dbc0fea319b63458d54fbee2994228c87b7722c'
        'encoder'='8be66a92e105b0903dd6fc10f03f09df8aa0dc46e511aed986baa5aaf2394bc9'
    }
    $manifest=Get-Content -LiteralPath "$lab\duplex-v0\turn-int8-v1.json" -Raw | ConvertFrom-Json
    $packed=Get-VoiceArtifact 'duplex-v0\turn-int8-v1.safetensors'
    if ((Get-FileHash -LiteralPath $packed.FullName).Hash -ne $manifest.sha256) { throw 'Pack mismatch' }
    foreach ($name in $weights.Keys) {
        $relative="duplex-v0\checkpoints\$name.safetensors"
        if (!(Test-Path -LiteralPath "$lab\$relative")) {continue}
        $file=Get-VoiceArtifact $relative
        if ($manifest.source.$name -eq $weights[$name] -and (Get-FileHash -LiteralPath $file.FullName).Hash -eq $weights[$name]) {
            Remove-Item -LiteralPath $file.FullName
        }
    }
}
if (!$KeepTorchSDK) {
    $site='env\Lib\site-packages'
    $record="$site\torch-2.5.1+cpu.dist-info\RECORD"
    if (!(Test-Path -LiteralPath "$lab\$record")) {return}
    foreach ($line in Get-Content -LiteralPath (Get-VoiceArtifact $record).FullName) {
        if ($line -cnotmatch '^torch/lib/([a-zA-Z0-9_.-]+\.lib),sha256=([A-Za-z0-9_-]{43}),([0-9]+)$') {continue}
        $relative="$site\torch\lib\$($Matches[1])"
        $expected=$Matches[2]
        $size=[long]$Matches[3]
        if (!(Test-Path -LiteralPath "$lab\$relative")) {continue}
        $file=Get-VoiceArtifact $relative
        $sha=[Security.Cryptography.SHA256]::Create()
        $stream=[IO.File]::OpenRead($file.FullName)
        try { $actual=[Convert]::ToBase64String($sha.ComputeHash($stream)).TrimEnd('=').Replace('+','-').Replace('/','_') }
        finally { $stream.Dispose(); $sha.Dispose() }
        if ($file.Length -eq $size -and $actual -ceq $expected) {Remove-Item -LiteralPath $file.FullName}
    }
}
