@echo off
setlocal
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"

echo Starting MCP servers in separate windows...

if exist "%ROOT%\mcp-calendar" (
    start "MCP Calendar" cmd /k "cd /d "%ROOT%\mcp-calendar" && (where uv >nul 2>&1 && uv run mcp-calendar || python -m mcp_calendar.server)"
) else (
    echo Skipping MCP Calendar: directory not found.
)

if exist "%ROOT%\mcp-gmail" (
    start "MCP Gmail" cmd /k "cd /d "%ROOT%\mcp-gmail" && (where uv >nul 2>&1 && uv run mcp-gmail || python -m mcp_gmail.server)"
) else (
    echo Skipping MCP Gmail: directory not found.
)

echo All MCP server windows launched.
pause
