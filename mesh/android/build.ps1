param([switch]$PreloadVoice,[string]$Renderer="$PSScriptRoot\..\..\..\whispera\electron-app\renderer-react\dist",[string]$Sdk="$env:LOCALAPPDATA\Android\Sdk",[string]$Out="$PSScriptRoot\build",[switch]$KeepIntermediates)
$ErrorActionPreference='Stop'
$bt=Join-Path $Sdk 'build-tools\35.0.0'
$android=Join-Path $Sdk 'platforms\android-35\android.jar'
$jdk=Join-Path $env:JAVA_HOME 'bin'
$env:PATH="$jdk;$env:PATH"
$store="$env:LOCALAPPDATA\JarvisMesh"
$sign=Join-Path $store "android.p12"
$pass=Join-Path $store 'android-password.xml'
$Out=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
foreach($p in @($store,$Out)){[IO.Directory]::CreateDirectory($p)|Out-Null}
function Invoke-BuildStep($tool) { & $tool @args; if ($LASTEXITCODE){throw "Failed $tool"} }
if (!(Test-Path "$Out\core.jar")) {
 Invoke-WebRequest -UseBasicParsing https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar -OutFile "$Out\core.jar"
}
if((Get-FileHash "$Out\core.jar").Hash -ne "8D8064C1636FDAEF7189DD9055C7D59950A8940A12F2293956446EC3C109FD82"){throw 'ZXing mismatch'}
if (!(Test-Path "$Renderer\index.html")){throw "Build the paired React renderer first"}
$Renderer=(Resolve-Path $Renderer).Path
$destination=$Out
$stageName="android-$([guid]::NewGuid().ToString('N'))"
$stage=Join-Path $destination $stageName
New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
$Out=$stage
Push-Location $PSScriptRoot
try {
 foreach($p in @("$Out\classes","$Out\dex")){[IO.Directory]::CreateDirectory($p)|Out-Null}
 Copy-Item -LiteralPath "$destination\core.jar" -Destination "$Out\core.jar"
 . "$PSScriptRoot\speech.ps1"
 if (!(Test-Path $sign)){
  if (!(Test-Path $pass)){
  $env:JARVIS_SIGN=[guid]::NewGuid().ToString('N')
  ConvertTo-SecureString $env:JARVIS_SIGN -AsPlainText -Force | Export-Clixml $pass
  }
  $env:JARVIS_SIGN=[System.Net.NetworkCredential]::new("",(Import-Clixml $pass)).Password
  Invoke-BuildStep "$jdk\keytool.exe" -genkeypair -keystore $sign -alias jarvis -keyalg RSA -keysize 3072 -validity 9000 "-storepass:env" JARVIS_SIGN "-keypass:env" JARVIS_SIGN -dname "CN=Jarvis Android,OU=Mobile,O=AVIDS2"
 }
 $env:JARVIS_SIGN=[System.Net.NetworkCredential]::new('',(Import-Clixml $pass)).Password
 $assets=Join-Path $Out "renderer-$([guid]::NewGuid().ToString('N'))"
 Copy-Item -LiteralPath $Renderer -Destination $assets -Recurse
 Copy-Item "..\native-pi.js" "$assets\native-pi.js"
 $index=Join-Path $assets "index.html"
 $html=[IO.File]::ReadAllText($index)
 if(!$html.Contains('</head>')){throw 'Missing WebView document head'}
 [IO.File]::WriteAllText($index,$html.Replace('</head>','<script src="./native-pi.js"></script></head>'),[Text.UTF8Encoding]::new($false))
 Invoke-BuildStep "$bt\aapt.exe" package -f -M AndroidManifest.xml -S res -A $assets -I $android -F "$Out\base.apk"
 Invoke-BuildStep "$jdk\javac.exe" -encoding UTF-8 -source 8 -target 8 -classpath "$android;$Out\core.jar;$Out\classes.jar;$Out\bzip.jar;$cache\kotlin.jar" -d "$Out\classes" Home.java AppAction.java Inputs.java Notices.java ScreenHelp.java Drive.java Link.java Boot.java LocalSpeech.java SpeechApi.java VoiceModels.java TurnGate.java EchoMatcher.java
 Invoke-BuildStep "$jdk\jar.exe" cf "$Out\code.jar" -C "$Out\classes" .
 Invoke-BuildStep "$Sdk\build-tools\36.1.0\d8.bat" --min-api 26 --lib $android --output "$Out\dex" "$Out\code.jar" "$Out\core.jar" "$Out\classes.jar" "$Out\bzip.jar" "$cache\kotlin.jar"
 Push-Location "$Out\dex"
 try { Invoke-BuildStep "$bt\aapt.exe" add "$Out\base.apk" classes.dex @libs } finally {Pop-Location}
 Invoke-BuildStep "$bt\zipalign.exe" -f 4 "$Out\base.apk" "$Out\aligned.apk"
 $apk="$Out\Qilo-0.9.2-Android.apk"
 Invoke-BuildStep "$bt\apksigner.bat" sign --ks $sign --ks-pass env:JARVIS_SIGN --out $apk "$Out\aligned.apk"
 Invoke-BuildStep "$bt\apksigner.bat" verify --verbose $apk
 Move-Item -LiteralPath $apk -Destination (Join-Path $destination (Split-Path $apk -Leaf)) -Force
 if(Test-Path -LiteralPath "$apk.idsig"){
  Move-Item -LiteralPath "$apk.idsig" -Destination (Join-Path $destination (Split-Path "$apk.idsig" -Leaf)) -Force
 }
} finally {
 Remove-Item Env:JARVIS_SIGN -ErrorAction SilentlyContinue
 Pop-Location
 if(!$KeepIntermediates -and (Test-Path -LiteralPath $stage)){
  $dir=Get-Item -LiteralPath $stage
  if($dir.Parent.FullName -eq (Get-Item -LiteralPath $destination).FullName -and
     $dir.Name -eq $stageName -and !($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)){
   Remove-Item -LiteralPath $dir.FullName -Recurse -Force
  }
 }
}
