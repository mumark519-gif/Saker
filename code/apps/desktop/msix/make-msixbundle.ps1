# Joins Saker-x64.msix and Saker-arm64.msix into one Saker.msixbundle for the Microsoft Store,
# so people on Intel/AMD and on Arm (Snapdragon) Windows 10/11 PCs both get a native app.
param(
  [string]$Version = "1.0.0.0",
  [string]$In = "..",
  [string]$Out = "..\Saker.msixbundle"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$dir = Join-Path $env:TEMP "saker-msixbundle"
if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
New-Item -ItemType Directory -Path $dir | Out-Null
$found = Get-ChildItem (Join-Path $In "Saker-*.msix")
if ($found.Count -lt 1) { throw "No Saker-<arch>.msix files in $In" }
$found | ForEach-Object { Copy-Item $_.FullName $dir }
$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" | Sort-Object FullName -Descending | Select-Object -First 1
if (-not $makeappx) { throw "makeappx.exe not found: install the Windows 10/11 SDK" }
& $makeappx.FullName bundle /o /d $dir /bv $Version /p $Out
if ($LASTEXITCODE -ne 0) { throw "makeappx bundle failed" }
Write-Host "Made $Out from $($found.Name -join ', ')"
