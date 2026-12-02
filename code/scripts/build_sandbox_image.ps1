# Build the Saker sandbox image used by agent/IDE terminal execution.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dockerfile = Join-Path $root "infra\docker\sandbox\Dockerfile"
$context = Join-Path $root "infra\docker\sandbox"
Write-Host "Building saker-sandbox:local from $dockerfile"
docker build -t saker-sandbox:local -f $dockerfile $context
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "OK — image saker-sandbox:local ready"
docker image inspect saker-sandbox:local --format "{{.Id}} {{.Size}}"
