# Run the MCP Calendar server (stdio transport for Cursor / Claude Desktop).
# Usage: .\run-server.ps1   or   pwsh -File run-server.ps1

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir

# Prefer uv; fallback to python -m if uv not available
$useUv = $null -ne (Get-Command uv -ErrorAction SilentlyContinue)
if ($useUv) {
    Write-Host "Starting MCP Calendar server (uv)..." -ForegroundColor Cyan
    & uv run mcp-calendar
} else {
    Write-Host "Starting MCP Calendar server (python)..." -ForegroundColor Cyan
    & python -m mcp_calendar.server
}
