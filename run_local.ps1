<#
.SYNOPSIS
  Run the full stack locally on Windows without Docker: embedded PostgreSQL 16
  (from the `pgserver` pip package), the MCP server on :8001 and Streamlit on :8501.
  Equivalent to `docker compose up --build` for machines without Docker Desktop.
#>
param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host ".env created from .env.example - put GEMINI_API_KEY / GROQ_API_KEY in it, then re-run." -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating .venv (reusing system packages like torch) and installing requirements..."
    python -m venv --system-site-packages .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip -q
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt pgserver
}

function Test-PortListening([int]$port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}

# --- PostgreSQL (data lives outside the repo so OneDrive does not sync the live cluster) ---
$pgBin  = Join-Path $root ".venv\Lib\site-packages\pgserver\pginstall\bin"
$pgData = Join-Path $env:LOCALAPPDATA "hr-it-helpdesk\pgdata"
$pgLog  = Join-Path $env:LOCALAPPDATA "hr-it-helpdesk\postgres.log"
if (-not (Test-Path $pgData)) { New-Item -ItemType Directory -Force (Split-Path $pgData) | Out-Null }
$ready = & "$pgBin\pg_isready.exe" -h localhost -p 5432 2>$null
if ($LASTEXITCODE -ne 0) {
    if (-not (Test-Path "$pgData\PG_VERSION")) {
        & "$pgBin\initdb.exe" -D "$pgData" -U helpdesk --auth=trust -E UTF8 | Select-Object -Last 2
    }
    & "$pgBin\pg_ctl.exe" -D "$pgData" -l "$pgLog" -o "-p 5432" start
}
$dbCount = & "$pgBin\psql.exe" -h localhost -p 5432 -U helpdesk -d postgres -tAc "SELECT count(*) FROM pg_database WHERE datname='helpdesk';"
if ([int]($dbCount.Trim()) -eq 0) {
    & "$pgBin\createdb.exe" -h localhost -p 5432 -U helpdesk helpdesk
}
$tableCount = & "$pgBin\psql.exe" -h localhost -p 5432 -U helpdesk -d helpdesk -tAc "SELECT count(*) FROM information_schema.tables WHERE table_name='employees';"
if ([int]($tableCount.Trim()) -eq 0) {
    & "$pgBin\psql.exe" -h localhost -p 5432 -U helpdesk -d helpdesk -v ON_ERROR_STOP=1 -f ".\db\init.sql" | Select-Object -Last 3
}
Write-Host "PostgreSQL  ready   localhost:5432 (db=helpdesk)"

# --- MCP server (server.py does not load .env, so pass the DB settings explicitly) ---
if (-not (Test-PortListening 8001)) {
    $env:POSTGRES_HOST = "localhost"; $env:POSTGRES_PORT = "5432"
    $env:POSTGRES_DB = "helpdesk";    $env:POSTGRES_USER = "helpdesk"; $env:POSTGRES_PASSWORD = "helpdesk_pw"
    Start-Process -FilePath "$root\.venv\Scripts\python.exe" -ArgumentList "mcp_server\server.py" `
        -WorkingDirectory $root -RedirectStandardOutput "$root\mcp.log" -RedirectStandardError "$root\mcp.err.log" -WindowStyle Hidden | Out-Null
    Start-Sleep -Seconds 4
}
Write-Host "MCP server   ready   localhost:8001/sse"

# --- Streamlit app ---
if (-not (Test-PortListening 8501)) {
    Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
        -ArgumentList "-m","streamlit","run","app.py","--server.address=127.0.0.1","--server.port=8501","--browser.gatherUsageStats=false" `
        -WorkingDirectory $root -RedirectStandardOutput "$root\streamlit.log" -RedirectStandardError "$root\streamlit.err.log" -WindowStyle Hidden | Out-Null
    Start-Sleep -Seconds 3
}
Write-Host "Streamlit    ready   http://localhost:8501  (first load takes ~1 min while ChromaDB/the embedding model load)"
if (-not $NoBrowser) { Start-Process "http://localhost:8501" }
