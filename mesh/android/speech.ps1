# Invoked by build.ps1. Only private builds may preload the upstream models.
$cache=if($env:JARVIS_SPEECH_CACHE){$env:JARVIS_SPEECH_CACHE}else{"$destination\downloads"}
[IO.Directory]::CreateDirectory($cache)|Out-Null
function Get-SpeechDependency($name,$url,$hash){
 $file=Join-Path $cache $name
 if(!(Test-Path $file)){
  Invoke-BuildStep curl.exe -fsSL --retry 4 -C - -o "$file.part" $url
  if((Get-FileHash "$file.part").Hash -ne $hash){throw "Invalid $name"}
  Move-Item -LiteralPath "$file.part" -Destination $file
 }
 if((Get-FileHash $file).Hash -ne $hash){throw "Invalid $name"}
}
$gh='https://github.com/k2-fsa/sherpa-onnx/releases/download'
$maven='https://repo.maven.apache.org/maven2'
Get-SpeechDependency sherpa-onnx-1.12.23.aar "$gh/v1.12.23/sherpa-onnx-1.12.23.aar" 67aa920e08c6fb6d784009ae8c58f8a151c59041bdf77fd90bbbe56eb9522975
Get-SpeechDependency kotlin.jar "$maven/org/jetbrains/kotlin/kotlin-stdlib/2.1.21/kotlin-stdlib-2.1.21.jar" 263BDC679E1F62012DB7B091796279B6D71CF36F4797A98FF1ACE05835F201C8
Get-SpeechDependency ant.jar "$maven/org/apache/ant/ant/1.10.15/ant-1.10.15.jar" 763ACDA4A69588C9EA8817A952851FF0C2FC4BFFA1D081C2565DC407F29D5794
$vad="$PSScriptRoot\..\..\..\whispera\model\vad\silero_vad.onnx"
if((Get-FileHash $vad).Hash -ne '591F853590D11DDDE2F2A54F9E7CCECB2533A8AF7716330E8ADFA6F3849787A9'){throw 'VAD mismatch'}
Copy-Item $vad "$Out\dex\silero_vad.onnx"
Copy-Item "$PSScriptRoot\..\..\distribution\SILERO-LICENSE" "$Out\dex\SILERO-LICENSE"
$libs=@("ORT-LICENSE.txt","ZXING-LICENSE.txt")
foreach($notice in $libs){Copy-Item "$PSScriptRoot\$notice" "$Out\dex\$notice"}
$libs+=@('silero_vad.onnx','SILERO-LICENSE')
Push-Location $Out
try{
 Invoke-BuildStep "$jdk\jar.exe" xf "$cache\sherpa-onnx-1.12.23.aar" classes.jar jni
 Invoke-BuildStep "$jdk\jar.exe" xf "$cache\ant.jar" org/apache/tools/bzip2
 Invoke-BuildStep "$jdk\jar.exe" cf bzip.jar org/apache/tools/bzip2
 foreach($abi in 'arm64-v8a','x86_64'){
  [IO.Directory]::CreateDirectory("$Out\dex\lib\$abi")|Out-Null
  foreach($lib in 'libonnxruntime.so','libsherpa-onnx-jni.so'){
   Copy-Item "jni\$abi\$lib" "dex\lib\$abi\$lib"
   $libs+="lib/$abi/$lib"
  }
 }
 if($PreloadVoice){
  foreach($archive in 'sherpa-onnx-paraformer-zh-small-2024-03-09.tar.bz2','sherpa-onnx-streaming-zipformer-multi-zh-hans-int8-2023-12-13.tar.bz2','vits-icefall-zh-aishell3.tar.bz2'){
   Copy-Item "$cache\$archive" "dex\$archive"
   $libs+=$archive
  }
 }
}finally{Pop-Location}
