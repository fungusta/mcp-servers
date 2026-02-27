@echo off
cd /d "%~dp0"
echo Starting MCP Gmail server...
uv run mcp-gmail
%CMD%
