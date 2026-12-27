# Packs the built Saker desktop app (saker.exe) into an MSIX for the Microsoft Store.
# Run after `npm run tauri -- build --no-bundle [--target ...]` on Windows. Uses makeappx.exe from the Windows SDK.
#   -Arch is x64 or arm64. Run once per architecture, then make-msixbundle.ps1 joins them for the Store.
#   -IdentityName / -Publisher / -PublisherDisplayName come from Partner Center → your app → Product identity.
#   -Version must be four numbers ending in .0 (the Store requires the last one to be 0).
param(
  [string]$IdentityName = "Saker.Saker",
  [string]$Publisher = "CN=Saker",
  [string]$PublisherDisplayName = "Saker",
  [string]$Version = "1.0.0.0",
  [ValidateSet("x64", "arm64")][string]$Arch = "x64",
  [string]$Exe = "",
  [string]$Out = ""
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Version -notmatch '^\d+\.\d+\.\d+\.0$') { throw "Version must look like 1.2.3.0" }
if (-not $Exe) { $Exe = if ($Arch -eq "arm64") { "..\src-tauri\target\aarch64-pc-windows-msvc\release\saker.exe" } else { "..\src-tauri\target\x86_64-pc-windows-msvc\release\saker.exe" } }
if ($Arch -eq "x64" -and -not (Test-Path $Exe)) { $Exe = "..\src-tauri\target\release\saker.exe" }
if (-not $Out) { $Out = "..\Saker-$Arch.msix" }
if (-not (Test-Path $Exe)) { throw "Build the app first: $Exe is missing" }

$layout = Join-Path $env:TEMP "saker-msix-layout-$Arch"
if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
New-Item -ItemType Directory -Path $layout | Out-Null
Copy-Item $Exe (Join-Path $layout "saker.exe")
Copy-Item "Assets" (Join-Path $layout "Assets") -Recurse

$manifest = Get-Content "AppxManifest.xml" -Raw
$manifest = $manifest.Replace("__IDENTITY_NAME__", $IdentityName).Replace("__PUBLISHER__", [Security.SecurityElement]::Escape($Publisher))
$manifest = $manifest.Replace("__PUBLISHER_DISPLAY_NAME__", [Security.SecurityElement]::Escape($PublisherDisplayName)).Replace("__VERSION__", $Version).Replace("__ARCH__", $Arch)
Set-Content -Path (Join-Path $layout "AppxManifest.xml") -Value $manifest -Encoding UTF8

$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" | Sort-Object FullName -Descending | Select-Object -First 1
if (-not $makeappx) { throw "makeappx.exe not found: install the Windows 10/11 SDK" }

# resources.pri tells Windows which icon size to use; without it the taskbar shows the big tile icon, scaled down.
$makepri = Join-Path $makeappx.DirectoryName "makepri.exe"
$priConfig = Join-Path $env:TEMP "saker-priconfig-$Arch.xml"
& $makepri createconfig /cf $priConfig /dq en-US /o
if ($LASTEXITCODE -ne 0) { throw "makepri createconfig failed" }
# Keep every icon in the one file: the default splits sizes and languages into extra packages.
[xml]$config = Get-Content $priConfig
if ($config.resources.packaging) { $config.resources.RemoveChild($config.resources.SelectSingleNode("packaging")) | Out-Null; $config.Save($priConfig) }
& $makepri new /pr $layout /cf $priConfig /mn (Join-Path $layout "AppxManifest.xml") /of (Join-Path $layout "resources.pri") /o
if ($LASTEXITCODE -ne 0) { throw "makepri new failed" }
& $makeappx.FullName pack /o /d $layout /p $Out
if ($LASTEXITCODE -ne 0) { throw "makeappx failed" }
Write-Host "Made $Out"
