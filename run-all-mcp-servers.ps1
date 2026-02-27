# Run all MCP servers in this project, each in its own terminal window.
# Usage: .\run-all-mcp-servers.ps1   or   pwsh -File run-all-mcp-servers.ps1

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot

$servers = @(
    @{
        Name   = "MCP Calendar"
        Dir    = Join-Path $projectRoot "mcp-calendar"
        Command = "uv run mcp-calendar"
        Fallback = "python -m mcp_calendar.server"
    },
    @{
        Name   = "MCP Gmail"
        Dir    = Join-Path $projectRoot "mcp-gmail"
        Command = "uv run mcp run src/mcp_gmail/server.py"
        Fallback = "python -m mcp_gmail.server"
    }
)

$useUv = $null -ne (Get-Command uv -ErrorAction SilentlyContinue)
foreach ($s in $servers) {
    if (-not (Test-Path $s.Dir)) {
        Write-Host "Skipping $($s.Name): directory not found ($($s.Dir))" -ForegroundColor Yellow
        continue
    }
    $cmd = if ($useUv) { $s.Command } else { $s.Fallback }
    Write-Host "Starting $($s.Name) in new window..." -ForegroundColor Cyan
    Start-Process powershell -ArgumentList @(
        "-NoExit",
        "-Command",
        "Set-Location '$($s.Dir)'; Write-Host 'Running $($s.Name)' -ForegroundColor Green; $cmd"
    )
}

Write-Host "All MCP server windows launched." -ForegroundColor Green
