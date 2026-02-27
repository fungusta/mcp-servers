# Run the MCP Gmail server (stdio transport for Cursor / Claude Desktop).
# Usage: .\run-server.ps1   or   pwsh -File run-server.ps1

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir

$useUv = $null -ne (Get-Command uv -ErrorAction SilentlyContinue)
if ($useUv) {
    Write-Host "Starting MCP Gmail server (uv)..." -ForegroundColor Cyan
    & uv run mcp run src/mcp_gmail/server.py
} else {
    Write-Host "Starting MCP Gmail server (python)..." -ForegroundColor Cyan
    & python -m mcp_gmail.server
}
