@echo off
cd /d "%~dp0"
echo Starting MCP Calendar server...
uv run mcp-calendar
pause
