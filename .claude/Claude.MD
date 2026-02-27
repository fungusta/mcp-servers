# CLAUDE.md — MCP Server Project Guidelines

This file provides guidance for Claude when working on MCP (Model Context Protocol) server projects. Follow these conventions consistently across all MCP server code.

---

## Project Overview

This is an MCP server project. MCP servers expose tools, resources, and prompts to AI clients (like Claude) via a standardized protocol. All code in this project should follow MCP best practices.

---

## Naming Conventions

### Server Names
- **Python**: `{service}_mcp` — e.g., `slack_mcp`, `github_mcp`
- **Node/TypeScript**: `{service}-mcp-server` — e.g., `slack-mcp-server`, `github-mcp-server`
- Names should be lowercase, descriptive, and service-specific. No version numbers.

### Tool Names
- Use `snake_case` with a service prefix: `{service}_{action}_{resource}`
- Examples: `slack_send_message`, `github_create_issue`, `notion_search_pages`
- Always start with an action verb: `get`, `list`, `search`, `create`, `update`, `delete`
- Include the service prefix — this server may run alongside others, so tool names must be unambiguous

### File & Module Names
- Keep consistent with language conventions (snake_case for Python, camelCase/kebab-case for TS)

---

## Transport

Choose the appropriate transport layer:

| Scenario | Transport |
|---|---|
| Local integrations, CLI tools, desktop apps | **stdio** |
| Remote servers, multi-client, cloud deployment | **Streamable HTTP** |

- **stdio**: Do NOT log to stdout — use stderr only. The client reads stdout as protocol messages.
- **Streamable HTTP**: Preferred over SSE (which is deprecated). Bind locally to `127.0.0.1`, not `0.0.0.0`.
- Avoid SSE transport for new servers.

---

## Tool Design

### Descriptions
- Tool descriptions must be narrow and unambiguous — they directly influence how the AI selects tools.
- The description must precisely match the actual functionality. Do not over-promise.

### Annotations
Always provide tool annotations:

```typescript
{
  readOnlyHint: true,       // Tool does not modify state
  destructiveHint: false,   // Tool will not delete or overwrite data
  idempotentHint: true,     // Safe to call multiple times with same args
  openWorldHint: true       // Tool talks to external systems
}
```

Annotations are hints to the client, not security guarantees.

### Operations
- Keep tools atomic and focused — one tool, one responsibility
- Do not combine unrelated operations into a single tool
- Prefer explicit parameters over implicit behavior

---

## Response Formats

All data-returning tools should support a `response_format` parameter:

- `"markdown"` (default): Human-readable, formatted with headers/lists, timestamps in readable form, IDs shown in parentheses
- `"json"`: Machine-readable, all fields and metadata included, consistent types

```python
# Example: Python
if response_format == "json":
    return json.dumps(data)
else:
    return format_as_markdown(data)
```

---

## Pagination

For any tool that returns a list of items:

- Support `limit` (default: 20–50) and `offset` or `cursor` parameters
- Never load all results into memory
- Always return pagination metadata:

```json
{
  "items": [...],
  "total": 150,
  "count": 20,
  "offset": 0,
  "has_more": true,
  "next_offset": 20
}
```

---

## Security

### Credentials
- Store all API keys and secrets in environment variables — never hardcoded
- Validate credentials at server startup; fail fast with a clear error if missing
- For OAuth, use OAuth 2.1 with validated tokens scoped to your server

### Input Validation
- Use schema validation for all inputs (Pydantic for Python, Zod for TypeScript)
- Sanitize file paths to prevent directory traversal
- Validate URLs and external identifiers
- Prevent command injection in any system calls
- Check parameter sizes and ranges

### Error Handling
- Do not expose internal error details or stack traces to clients
- Log security-relevant errors on the server side
- Return helpful, specific error messages with suggested next steps:

```typescript
return {
  isError: true,
  content: [{
    type: "text",
    text: `Error: ${error.message}. Tip: Try reducing the date range or adding filters.`
  }]
};
```

- Use standard JSON-RPC error codes for protocol-level errors
- Report tool execution errors inside the result object (not as protocol errors)
- Always clean up resources (connections, file handles) after errors

### DNS Rebinding (HTTP servers)
- Validate the `Origin` header on incoming connections
- Bind to `127.0.0.1` for local HTTP servers

---

## Error Handling Patterns

```python
# Python example
try:
    result = perform_operation(args)
    return [TextContent(type="text", text=format_result(result))]
except AuthError as e:
    return [TextContent(type="text", text=f"Authentication failed: {e}. Check your API key.")]
except RateLimitError as e:
    return [TextContent(type="text", text=f"Rate limit exceeded. Retry after {e.retry_after}s.")]
except Exception as e:
    logger.error(f"Unexpected error: {e}", exc_info=True)
    return [TextContent(type="text", text="An unexpected error occurred. Check server logs.")]
```

---

## Testing

All tools should have tests covering:

- **Functional**: Valid inputs, edge cases, invalid inputs
- **Integration**: Real or mocked external API calls
- **Security**: Auth failures, bad inputs, injection attempts
- **Pagination**: Correct behavior at boundaries
- **Error handling**: Resource cleanup, error message quality

---

## Documentation

Every tool must be documented with:

- A description of what it does (used directly in the tool schema)
- All parameters with types, defaults, and valid values
- At least 2–3 usage examples
- Any required permissions or access levels
- Rate limit behavior if applicable

---

## README Maintenance

After making code changes, review the README and update it if the changes affect anything user-facing. This includes:

- New or removed tools, resources, or prompts
- Changed tool names, parameters, or behavior
- New environment variables or configuration options
- Updated setup, installation, or authentication steps
- Changed transport type or deployment model
- Deprecated features or breaking changes

If the change is purely internal (refactoring, bug fixes, logging improvements) and nothing observable changes for the user or integrator, no README update is needed.

---

## Common Pitfalls to Avoid

- **Logging to stdout** on stdio servers — always use stderr
- **Missing service prefix** on tool names — `send_message` → `slack_send_message`
- **Vague tool descriptions** that confuse tool selection
- **Loading unbounded result sets** — always paginate
- **Hardcoded secrets** — always use environment variables
- **Swallowing errors silently** — always return `isError: true` with a message
- **Using SSE transport** — use Streamable HTTP instead
- **Exposing stack traces** to clients — log server-side only