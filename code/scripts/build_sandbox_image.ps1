# Build the Kernel sandbox image used by agent/IDE terminal execution.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dockerfile = Join-Path $root "infra\docker\sandbox\Dockerfile"
$context = Join-Path $root "infra\docker\sandbox"
Write-Host "Building kernel-sandbox:local from $dockerfile"
docker build -t kernel-sandbox:local -f $dockerfile $context
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "OK — image kernel-sandbox:local ready"
docker image inspect kernel-sandbox:local --format "{{.Id}} {{.Size}}"
