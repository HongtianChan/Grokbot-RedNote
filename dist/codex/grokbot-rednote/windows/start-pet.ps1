# Build the desktop pet on first launch, then open it.
# The WebView2 SDK is cached under %LOCALAPPDATA%\Grokbot-RedNote\pet-sdk.
#Requires -Version 5.1
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch {
}

$SdkVersion = "1.0.2792.45"
$root = Split-Path -Parent $PSScriptRoot
$log = Join-Path $env:TEMP "grokbot-rednote-pet.log"
$hostDir = Join-Path $env:LOCALAPPDATA "Grokbot-RedNote\pet-host"
$sdkRoot = Join-Path $env:LOCALAPPDATA ("Grokbot-RedNote\pet-sdk\" + $SdkVersion)

function Write-PetLog([string]$text) {
  $line = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $text
  Add-Content -Path $log -Value $line
}

function Show-PetError([string]$text) {
  Write-PetLog $text
  Add-Type -AssemblyName System.Windows.Forms
  [System.Windows.Forms.MessageBox]::Show($text, "Grokbot-RedNote") | Out-Null
  exit 1
}

function Find-Csc {
  $csc64 = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
  $csc32 = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
  if (Test-Path $csc64) { return @{ Path = $csc64; Rid = "win-x64"; Platform = "x64" } }
  if (Test-Path $csc32) { return @{ Path = $csc32; Rid = "win-x86"; Platform = "x86" } }
  return $null
}

function Copy-SdkFile([string]$source, [string]$destName) {
  if (-not (Test-Path $source)) {
    Show-PetError ("Missing " + $destName + " in the WebView2 package.")
  }
  $dest = Join-Path $hostDir $destName
  $copy = -not (Test-Path $dest)
  if (-not $copy) {
    $copy = (Get-Item $source).LastWriteTimeUtc -gt (Get-Item $dest).LastWriteTimeUtc
  }
  if ($copy) {
    Copy-Item $source $dest -Force
  }
  return $dest
}

try {
  New-Item -ItemType Directory -Force -Path $hostDir | Out-Null
  $compiler = Find-Csc
  if (-not $compiler) {
    Show-PetError ".NET Framework 4.x csc.exe was not found."
  }

  $extract = Join-Path $sdkRoot "extract"
  $coreSrc = Join-Path $extract "lib\net462\Microsoft.Web.WebView2.Core.dll"
  $formsSrc = Join-Path $extract "lib\net462\Microsoft.Web.WebView2.WinForms.dll"
  $loaderSrc = Join-Path $extract ("runtimes\" + $compiler.Rid + "\native\WebView2Loader.dll")
  if (-not (Test-Path $coreSrc) -or -not (Test-Path $formsSrc) -or -not (Test-Path $loaderSrc)) {
    New-Item -ItemType Directory -Force -Path $sdkRoot | Out-Null
    $pkg = Join-Path $sdkRoot ("Microsoft.Web.WebView2." + $SdkVersion + ".nupkg")
    $url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/" + $SdkVersion + "/microsoft.web.webview2." + $SdkVersion + ".nupkg"
    Write-PetLog ("Downloading " + $url)
    Invoke-WebRequest -Uri $url -OutFile $pkg -UseBasicParsing
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($pkg, $extract)
  }

  $coreDll = Copy-SdkFile $coreSrc "Microsoft.Web.WebView2.Core.dll"
  $formsDll = Copy-SdkFile $formsSrc "Microsoft.Web.WebView2.WinForms.dll"
  Copy-SdkFile $loaderSrc "WebView2Loader.dll" | Out-Null

  $cs = Join-Path $PSScriptRoot "PetHost.cs"
  $manifest = Join-Path $PSScriptRoot "pet.manifest"
  $exe = Join-Path $hostDir "GrokbotRedNotePet.exe"
  $needBuild = -not (Test-Path $exe)
  if (-not $needBuild) {
    $exeTime = (Get-Item $exe).LastWriteTimeUtc
    if ((Get-Item $cs).LastWriteTimeUtc -gt $exeTime) { $needBuild = $true }
    if ((Get-Item $manifest).LastWriteTimeUtc -gt $exeTime) { $needBuild = $true }
  }
  if ($needBuild) {
    $cscArgs = @(
      "/nologo",
      "/target:winexe",
      ("/platform:" + $compiler.Platform),
      "/optimize+",
      ('/out:"' + $exe + '"'),
      ('/win32manifest:"' + $manifest + '"'),
      "/reference:System.Windows.Forms.dll",
      "/reference:System.Drawing.dll",
      ('/reference:"' + $coreDll + '"'),
      ('/reference:"' + $formsDll + '"'),
      ('"' + $cs + '"')
    ) -join " "
    $compile = New-Object System.Diagnostics.ProcessStartInfo
    $compile.FileName = $compiler.Path
    $compile.Arguments = $cscArgs
    $compile.UseShellExecute = $false
    $compile.RedirectStandardOutput = $true
    $compile.RedirectStandardError = $true
    $compile.CreateNoWindow = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $compile
    [void]$proc.Start()
    $output = $proc.StandardOutput.ReadToEnd() + $proc.StandardError.ReadToEnd()
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
      Show-PetError ("Could not compile the desktop pet.`r`n" + $output)
    }
    Write-PetLog "Compiled the desktop pet."
  }

  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $exe
  $psi.Arguments = '"' + $root + '"'
  $psi.WorkingDirectory = $root
  $psi.UseShellExecute = $true
  [System.Diagnostics.Process]::Start($psi) | Out-Null
} catch {
  Show-PetError $_.Exception.Message
}
