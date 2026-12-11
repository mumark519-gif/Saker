# Packs the built Saker desktop app (saker-code.exe) into an MSIX for the Microsoft Store.
# Run after `npm run tauri -- build --no-bundle` on Windows. Uses makeappx.exe from the Windows SDK.
#   -IdentityName / -Publisher / -PublisherDisplayName come from Partner Center → your app → Product identity.
#   -Version must be four numbers ending in .0 (the Store requires the last one to be 0).
param(
  [string]$IdentityName = "Saker.Saker",
  [string]$Publisher = "CN=Saker",
  [string]$PublisherDisplayName = "Saker",
  [string]$Version = "1.0.0.0",
  [string]$Exe = "..\src-tauri\target\release\saker-code.exe",
  [string]$Out = "..\Saker.msix"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Version -notmatch '^\d+\.\d+\.\d+\.0$') { throw "Version must look like 1.2.3.0" }
if (-not (Test-Path $Exe)) { throw "Build the app first: $Exe is missing" }

$layout = Join-Path $env:TEMP "saker-msix-layout"
if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
New-Item -ItemType Directory -Path $layout | Out-Null
Copy-Item $Exe (Join-Path $layout "saker-code.exe")
Copy-Item "Assets" (Join-Path $layout "Assets") -Recurse

$manifest = Get-Content "AppxManifest.xml" -Raw
$manifest = $manifest.Replace("__IDENTITY_NAME__", $IdentityName).Replace("__PUBLISHER__", [Security.SecurityElement]::Escape($Publisher))
$manifest = $manifest.Replace("__PUBLISHER_DISPLAY_NAME__", [Security.SecurityElement]::Escape($PublisherDisplayName)).Replace("__VERSION__", $Version)
Set-Content -Path (Join-Path $layout "AppxManifest.xml") -Value $manifest -Encoding UTF8

$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" | Sort-Object FullName -Descending | Select-Object -First 1
if (-not $makeappx) { throw "makeappx.exe not found: install the Windows 10/11 SDK" }
& $makeappx.FullName pack /o /d $layout /p $Out
if ($LASTEXITCODE -ne 0) { throw "makeappx failed" }
Write-Host "Made $Out"
