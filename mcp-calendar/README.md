# MCP Calendar Server

A Python MCP server that gives AI assistants (Cursor, Claude Desktop, etc.) full
read/write access to your calendars across **Google Calendar**, **Microsoft Outlook /
Microsoft 365**, **Apple iCloud**, and any **generic CalDAV** server
(Nextcloud, Fastmail, Radicale, Baikal, …).

## Tools

| Tool | Description |
|------|-------------|
| `list_calendars` | List all available calendars for a provider |
| `list_events` | Search and filter events by date range and keyword |
| `create_event` | Create a new event with attendees, location, recurrence |
| `update_event` | Partially update an existing event |
| `delete_event` | Permanently delete an event |
| `check_free_busy` | Check free/busy availability in a time window |

All tools accept a `provider` argument: `google`, `microsoft`, `apple`, or `caldav`.

---

## Quick Start

### 1. Prerequisites

- Python 3.10+
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (recommended) or pip

### 2. Install

```bash
cd mcp-calendar
uv sync
```

### 3. Configure

```bash
cp .env.example .env
# Edit .env and fill in credentials for the providers you want to use
```

Only providers with credentials present in `.env` are activated — the rest are silently skipped.

### 4. Run

```bash
uv run mcp run src/mcp_calendar/server.py
```

Or via the installed entry point:

```bash
uv run mcp-calendar
```

---

## Provider Setup

### Google Calendar

1. Go to [Google Cloud Console](https://console.cloud.google.com) → **APIs & Services** → **Library**.
2. Search for **Google Calendar API** and click **Enable**.
3. Go to **Credentials** → **Create Credentials** → **OAuth 2.0 Client ID**.
4. Choose **Desktop app** as the application type; give it a name.
5. Copy `client_id` and `client_secret` into `.env`.

```env
GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-...
GOOGLE_TOKEN_FILE=tokens/google_token.json
```

**Required scope:** `https://www.googleapis.com/auth/calendar`

On first run the server opens a browser tab to complete the OAuth flow. The token is saved to `tokens/google_token.json` and refreshed automatically.

---

### Microsoft Outlook / Microsoft 365

1. Sign in to [Azure Portal](https://portal.azure.com) → **App registrations** → **New registration**.
2. Name: anything (e.g. "MCP Calendar"). Supported account types: **Accounts in any org + personal**.
3. Add a redirect URI: `http://localhost` (type: **Public client / native**).
4. Go to **Authentication** → enable **Allow public client flows** → **Yes** → Save.
5. Go to **API permissions** → **Add a permission** → **Microsoft Graph** → **Delegated** → add `Calendars.ReadWrite` and `User.Read`.
6. Copy **Application (client) ID** and **Directory (tenant) ID** into `.env`.

```env
MICROSOFT_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
MICROSOFT_TENANT_ID=common
MICROSOFT_CLIENT_SECRET=        # leave empty for Device Code Flow
MICROSOFT_TOKEN_FILE=tokens/microsoft_token.bin
```

On first run the server prints a URL and a one-time code to the terminal. Visit the URL in a browser, enter the code, and sign in. The token is cached for future runs.

---

### Apple iCloud Calendar

Apple iCloud uses CalDAV with an **app-specific password** — never use your real Apple ID password here.

1. Sign in to [appleid.apple.com](https://appleid.apple.com).
2. Go to **Security** → **App-Specific Passwords** → **Generate**.
3. Name the password (e.g. "MCP Calendar") and copy the generated value.

```env
APPLE_CALDAV_USERNAME=you@icloud.com
APPLE_CALDAV_PASSWORD=xxxx-xxxx-xxxx-xxxx
```

The server connects to `https://caldav.icloud.com` automatically.

> **Note:** Two-factor authentication must be enabled on your Apple ID to generate app-specific passwords.

---

### Generic CalDAV (Nextcloud, Fastmail, Radicale, Baikal, …)

Find your CalDAV URL in your service's settings:

- **Nextcloud:** `https://your-server.com/remote.php/dav/`
- **Fastmail:** `https://caldav.fastmail.com/`
- **Radicale:** `http://localhost:5232/` (or wherever you host it)

```env
CALDAV_URL=https://caldav.example.com
CALDAV_USERNAME=your-username
CALDAV_PASSWORD=your-password
```

---

## Connecting to Cursor

Add to your Cursor MCP config (via **Cursor → Settings → MCP**):

```json
{
  "mcpServers": {
    "mcp-calendar": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:/Users/Ryzen/Projects/mcp-servers/mcp-calendar",
        "mcp-calendar"
      ]
    }
  }
}
```

Or using `mcp run` directly:

```json
{
  "mcpServers": {
    "mcp-calendar": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:/Users/Ryzen/Projects/mcp-servers/mcp-calendar",
        "mcp",
        "run",
        "src/mcp_calendar/server.py"
      ],
      "env": {}
    }
  }
}
```

---

## Connecting to Claude Desktop

Edit `%APPDATA%\Claude\claude_desktop_config.json` (Windows) or `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS):

```json
{
  "mcpServers": {
    "mcp-calendar": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:/Users/Ryzen/Projects/mcp-servers/mcp-calendar",
        "mcp-calendar"
      ]
    }
  }
}
```

---

## Project Structure

```
mcp-calendar/
├── pyproject.toml
├── .env.example
├── .gitignore
├── tokens/                          # OAuth token cache (gitignored)
└── src/
    └── mcp_calendar/
        ├── server.py                # FastMCP entry point — all 6 tools
        ├── config.py                # Reads .env, builds ProviderRegistry
        ├── models.py                # Pydantic models: Calendar, CalendarEvent, FreeBusyResult
        └── providers/
            ├── base.py              # CalendarProvider ABC + ProviderRegistry
            ├── google.py            # Google Calendar
            ├── microsoft.py         # Microsoft Graph (MSAL + Device Code Flow)
            └── caldav_provider.py   # Apple iCloud + generic CalDAV
```

---

## Security

- **Never commit** `.env` or the `tokens/` directory — both are in `.gitignore`.
- For Apple iCloud, always use an **app-specific password**, not your main Apple ID password.
- For Microsoft, Device Code Flow means no client secret is stored on disk; only the refresh token cache is saved locally.
- OAuth tokens (Google, Microsoft) are stored locally in `tokens/` and refreshed automatically.
