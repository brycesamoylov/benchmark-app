[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Workspace, [int]$Port=8001)
$ErrorActionPreference="Stop"
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $repoRoot
try {
    python -m packages.development.synthetic --workspace $Workspace
    if ($LASTEXITCODE -ne 0) { throw "Synthetic setup failed; existing workspaces are never rebuilt." }
    $selectedWorkspace=(Resolve-Path $Workspace).Path
    $env:BENCHMARK_CONFIG_DIR=Join-Path $selectedWorkspace "config"
    $env:BENCHMARK_SETTINGS_FILE=Join-Path $selectedWorkspace "runtime.env"
    $env:BENCHMARK_ORGANIZATION_PATH=Join-Path $env:BENCHMARK_CONFIG_DIR "organization.json"
    $env:BENCHMARK_PORTFOLIO_PATH=Join-Path $env:BENCHMARK_CONFIG_DIR "portfolio.csv"
    $env:BENCHMARK_GOAL_CATALOG_PATH=Join-Path $env:BENCHMARK_CONFIG_DIR "goals\catalog.md"
    $env:BENCHMARK_GOAL_RULES_PATH=Join-Path $env:BENCHMARK_CONFIG_DIR "goals\rules.json"
    $env:BENCHMARK_EVIDENCE_LINKS_PATH=Join-Path $env:BENCHMARK_CONFIG_DIR "goals\evidence-links.json"
    $env:BENCHMARK_DATA_DIR=Join-Path $selectedWorkspace "data"
    $env:BENCHMARK_STATE_DIR=Join-Path $selectedWorkspace "state"
    $env:BENCHMARK_CACHE_DIR=Join-Path $selectedWorkspace "cache"
    $env:DASHBOARD_DATABASE_PATH=Join-Path $env:BENCHMARK_DATA_DIR "data\benchmark.sqlite"
    $env:DASHBOARD_STATIC_PATH=Join-Path $repoRoot "apps\dashboard\out"
    $env:DATABASE_URL="sqlite+pysqlite:///:memory:"
    if (-not (Test-Path (Join-Path $env:DASHBOARD_STATIC_PATH "index.html"))) {
        throw "Build the static dashboard before starting the synthetic demonstration."
    }
    Write-Host "Synthetic Benchmark: http://127.0.0.1:$Port/ — Ctrl+C stops it."
    python -m uvicorn apps.api.main:app --host 127.0.0.1 --port $Port --no-access-log
} finally { Pop-Location }
