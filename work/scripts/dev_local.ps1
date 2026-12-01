# Start a local Falcon stack on SQLite for end-to-end verification.
# Does not modify .env. Overrides DATABASE_URL for this process tree only.
param(
  [int]$ApiPort = 8000,
  [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
  throw "Missing $Python — create the venv and install requirements first."
}

New-Item -ItemType Directory -Force -Path (Join-Path $Root ".test-tmp") | Out-Null
$DbPath = Join-Path $Root ".test-tmp\falcon-local-e2e.db"
$env:PYTHONPATH = $Root
$env:APP_ENV = "development"
$env:DATABASE_URL = "sqlite:///$($DbPath.Replace('\','/'))"

& $Python -c "from app.models import Base; from app.database import engine; Base.metadata.create_all(bind=engine); print('schema_ok')"
& $Python -m alembic stamp head

Write-Host "Starting API on :$ApiPort with $env:DATABASE_URL"
Start-Process -FilePath $Python -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","$ApiPort" -WorkingDirectory $Root -WindowStyle Minimized
Start-Process -FilePath $Python -ArgumentList "-m","scripts.worker" -WorkingDirectory $Root -WindowStyle Minimized

$Frontend = Join-Path $Root "frontend"
if (Test-Path (Join-Path $Frontend "package.json")) {
  Write-Host "Starting frontend on :$FrontendPort"
  Start-Process -FilePath "npm" -ArgumentList "run","dev","--","--host","127.0.0.1","--port","$FrontendPort" -WorkingDirectory $Frontend -WindowStyle Minimized
}

Write-Host "Waiting for API health..."
for ($i = 0; $i -lt 60; $i++) {
  try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$ApiPort/system/health" -TimeoutSec 2
    if ($health.status -eq "ok") {
      Write-Host "API ready. Run: python -m scripts.local_e2e --base-url http://127.0.0.1:$ApiPort"
      exit 0
    }
  } catch {
    Start-Sleep -Seconds 1
  }
}
throw "API did not become healthy on port $ApiPort"
