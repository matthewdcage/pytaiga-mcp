# Auto-Login Setup for Claude Desktop

## Overview

The Taiga MCP server now supports **auto-login** using environment variables. This means you don't have to manually call the `login()` tool every time - the server will automatically authenticate on startup if credentials are configured.

## How It Works

1. **On Startup**: The MCP server reads environment variables (`TAIGA_API_URL`, `TAIGA_USERNAME`, `TAIGA_PASSWORD`)
2. **Auto-Login**: If all credentials are present, it automatically logs in and creates a session
3. **Transparent Usage**: All tool calls work without requiring a `session_id` parameter

## Setup Instructions

### Option 1: Configure Claude Desktop (Recommended)

Copy one of the provided config files to your Claude Desktop configuration directory:

**For macOS:**
```bash
cp claude-desktop-mcp-full.json ~/Library/Application\ Support/Claude/claude_desktop_config.json
```

**For Windows:**
```bash
copy claude-desktop-mcp-full.json %APPDATA%\Claude\claude_desktop_config.json
```

**For Linux:**
```bash
cp claude-desktop-mcp-full.json ~/.config/Claude/claude_desktop_config.json
```

The config file contains:
```json
{
  "mcpServers": {
    "taiga-mcp": {
      "command": "uv",
      "args": [
        "--directory",
        "/Volumes/dev-4tb/AA-GitHub/MCP/mcp-taiga",
        "run",
        "src/server.py"
      ],
      "env": {
        "TAIGA_API_URL": "https://project.ai-advantage.au/",
        "TAIGA_USERNAME": "matthew@hydradigital.com.au",
        "TAIGA_PASSWORD": "TaigaAdmin2025!",
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

### Option 2: Use .env File (For Development)

The `.env` file is already set up in the project directory but needs credentials filled in:

```bash
TAIGA_API_URL=https://project.ai-advantage.au/
TAIGA_USERNAME=matthew@hydradigital.com.au
TAIGA_PASSWORD=TaigaAdmin2025!
LOG_LEVEL=INFO
```

## Using Auto-Login

### Before (Manual Login Required)

```python
# Had to do this every time:
login_result = login(
    host="https://project.ai-advantage.au/",
    username="matthew@hydradigital.com.au",
    password="TaigaAdmin2025!"
)
session_id = login_result["session_id"]

# Then use session_id everywhere:
projects = list_projects(session_id=session_id)
task = create_task(
    session_id=session_id,
    project_id=123,
    subject="My Task"
)
```

### After (Auto-Login)

```python
# Just use the tools directly - no login needed!
projects = list_projects()
task = create_task(
    project_id=123,
    subject="My Task"
)
```

## Updated Tool Signatures

All tools now have **optional `session_id`** parameter:

```python
# Old signature (still works):
list_projects(session_id: str) -> List[Dict]

# New signature (session_id optional):
list_projects(session_id: str = "") -> List[Dict]

# Same for all tools:
create_task(project_id: int, subject: str, session_id: str = "", **kwargs)
create_user_story(project_id: int, subject: str, session_id: str = "", **kwargs)
list_tasks(project_id: int, session_id: str = "", **filters)
# etc...
```

## Verification

After setting up, restart Claude Desktop and check the logs:

**Success:**
```
INFO - Attempting auto-login for user 'matthew@hydradigital.com.au' on https://project.ai-advantage.au
INFO - Login successful for 'matthew@hydradigital.com.au'. Auth token acquired.
INFO - Auto-login successful! Session ID: xxxxxxxx...
```

**Not Configured:**
```
INFO - Auto-login not configured (missing TAIGA_API_URL, TAIGA_USERNAME, or TAIGA_PASSWORD)
```

## Fallback Behavior

If auto-login is **NOT** configured:
- You can still use manual login: `login(host, username, password)`
- All tools require the `session_id` parameter

If auto-login **IS** configured:
- Tools work without `session_id` parameter
- You can still manually login if needed (creates a separate session)
- Manual sessions override auto-login session when provided

## Security Notes

⚠️ **Important Security Considerations:**

1. **Credentials in Config**: The Claude Desktop config file contains plaintext passwords
   - File location: `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS)
   - Ensure file permissions are restricted: `chmod 600 claude_desktop_config.json`

2. **Alternative: Manual Login**: If you're concerned about storing credentials:
   - Don't set the environment variables
   - Use manual `login()` at the start of each session
   - Credentials are only stored in active session memory

3. **Session Persistence**: Auto-login sessions persist until:
   - Claude Desktop is restarted
   - The MCP server is restarted
   - Token expires (typically 24 hours in Taiga)

## Troubleshooting

### "No session_id provided and auto-login not configured"

**Cause**: Environment variables not set or missing

**Fix**:
1. Check Claude Desktop config includes all three variables:
   - `TAIGA_API_URL`
   - `TAIGA_USERNAME`
   - `TAIGA_PASSWORD`
2. Restart Claude Desktop
3. Check logs for auto-login status

### "Auto-login failed: [error message]"

**Possible causes**:
- Wrong credentials
- Invalid URL
- Network issue
- Taiga server down

**Fix**:
1. Verify credentials are correct
2. Test manual login to confirm credentials work
3. Check URL format (should be base URL, not `/api/v1/`)
4. Check Taiga server is accessible

### Tools still require session_id

**Cause**: Auto-login failed or not configured

**Fix**:
1. Check Claude Desktop logs for auto-login status
2. Restart Claude Desktop after updating config
3. Verify environment variables are set correctly

## Testing Auto-Login

You can test if auto-login works by using the MCP server directly:

```bash
cd /Volumes/dev-4tb/AA-GitHub/MCP/mcp-taiga

# Set environment variables
export TAIGA_API_URL="https://project.ai-advantage.au/"
export TAIGA_USERNAME="matthew@hydradigital.com.au"
export TAIGA_PASSWORD="TaigaAdmin2025!"

# Run the server (check logs for auto-login messages)
uv run src/server.py
```

## Configuration Examples

### Example 1: Production Setup (Auto-Login)
```json
{
  "mcpServers": {
    "taiga-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/mcp-taiga", "run", "src/server.py"],
      "env": {
        "TAIGA_API_URL": "https://taiga.mycompany.com/",
        "TAIGA_USERNAME": "bot@mycompany.com",
        "TAIGA_PASSWORD": "secure-bot-password",
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

### Example 2: Development Setup (Manual Login)
```json
{
  "mcpServers": {
    "taiga-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/mcp-taiga", "run", "src/server.py"],
      "env": {
        "LOG_LEVEL": "DEBUG"
      }
    }
  }
}
```

Then in Claude:
```
Please login to Taiga:
- Host: https://taiga.mycompany.com/
- Username: my-email@mycompany.com
- Password: my-password
```

## Benefits of Auto-Login

✅ **Convenience**: No need to login every time
✅ **Better UX**: Claude can use Taiga tools immediately
✅ **Fewer Errors**: No forgotten login steps
✅ **Automation**: Great for bot/automation accounts
✅ **Backward Compatible**: Manual login still works

## Migration Guide

If you're upgrading from a version without auto-login:

1. **Update your code**: Nothing required! Old code still works
2. **Update config**: Add environment variables to Claude Desktop config
3. **Test**: Verify auto-login works by calling a tool without `session_id`
4. **Optional**: Remove manual `login()` calls from your workflows

## Summary

| Setup | Claude Desktop Config | Usage |
|-------|---------------------|-------|
| **Auto-Login** | Include TAIGA_* env vars | `list_projects()` |
| **Manual Login** | No env vars | `login()` then `list_projects(session_id)` |
| **Mixed** | Include env vars | Both work! |

Choose auto-login for convenience, manual login for security-sensitive situations.


