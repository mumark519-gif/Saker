# Build Saker Code desktop (Tauri) installer when Rust toolchain is available.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command rustc -ErrorAction SilentlyContinue)) {
  Write-Host "BLOCKED: rustc not found. Install rustup from https://rustup.rs then re-run."
  exit 2
}

Set-Location "$root\apps\web"
if (-not (Test-Path node_modules)) { npm install }
npm run build

Set-Location "$root\apps\desktop"
$env:VITE_SAKER_SURFACE = "desktop"
if (-not (Test-Path node_modules)) { npm install }
npm run tauri build

Write-Host "Artifacts under apps\desktop\src-tauri\target\release\bundle\"
