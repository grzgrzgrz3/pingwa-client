# Install pingwa (for AI agents)

pingwa sends WhatsApp messages to the user's own phone and returns their replies.

## Option 1: remote server (recommended)

Add a remote MCP server with streamable HTTP transport:

```json
{
  "mcpServers": {
    "pingwa": { "url": "https://pingwa.dev/mcp" }
  }
}
```

The client signs in with OAuth on first use: the user approves in the browser and
connects their WhatsApp number there. No key to copy.

## Option 2: local stdio server

Needs `uv`. The user sends `join mcp` on WhatsApp to +48 797 882 513 and gets an API key
(`pw_...`) in the reply. Ask the user for the key; never invent one.

```json
{
  "mcpServers": {
    "pingwa": {
      "command": "uvx",
      "args": ["pingwa", "mcp"],
      "env": { "PINGWA_KEY": "pw_..." }
    }
  }
}
```

## Check

Call `check_status`. It returns the plan, the monthly quota left and whether the 24 h
WhatsApp reply window is open. Then call `notify` with a short test text.

Tools: `notify`, `ask`, `check_replies`, `check_status`, `upgrade`, `schedule`,
`list_schedules`, `cancel_schedule`. More: https://pingwa.dev/llms.txt
