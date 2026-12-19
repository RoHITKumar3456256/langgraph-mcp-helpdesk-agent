<#
.SYNOPSIS
  Stop whatever run_local.ps1 started: Streamlit (:8501), the MCP server (:8001) and PostgreSQL.
#>
$root = $PSScriptRoot
foreach ($port in 8501, 8001) {
    Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue; Write-Host "Stopped process on port $port (PID $_)" }
}
$pgData = Join-Path $env:LOCALAPPDATA "hr-it-helpdesk\pgdata"
$pgCtl  = Join-Path $root ".venv\Lib\site-packages\pgserver\pginstall\bin\pg_ctl.exe"
if ((Test-Path "$pgData\PG_VERSION") -and (Test-Path $pgCtl)) {
    & $pgCtl -D "$pgData" stop -m fast 2>$null
    Write-Host "PostgreSQL stopped"
}
Write-Host "Local stack stopped."
