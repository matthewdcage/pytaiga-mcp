# Claude Desktop MCP Configuration for Taiga

This guide shows you how to configure Claude Desktop to use the Taiga MCP server for project management.

## Quick Setup

### Option 1: Basic Configuration
Use the `claude-desktop-mcp.json` file for a simple setup:

```json
{
  "mcpServers": {
    "taiga-mcp": {
      "command": "uv",
      "args": [
        "--directory",
        "/Volumes/dev-4tb/AA-GitHub/MCP/pytaiga-mcp",
        "run",
        "src/server.py"
      ],
      "env": {
        "TAIGA_TRANSPORT": "stdio",
        "TAIGA_API_URL": "https://project.ai-advantage.au/api/v1/",
        "TAIGA_USERNAME": "matthew@hydradigital.com.au",
        "TAIGA_PASSWORD": "TaigaAdmin2025!",
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

### Option 2: Full Configuration
Use the `claude-desktop-mcp-full.json` file for advanced settings with all available options.

## Installation Steps

### 1. Locate Claude Desktop Configuration
The configuration file location depends on your operating system:

**macOS:**
```
~/Library/Application Support/Claude/claude_desktop_config.json
```

**Windows:**
```
%APPDATA%\Claude\claude_desktop_config.json
```

**Linux:**
```
~/.config/claude/claude_desktop_config.json
```

### 2. Backup Existing Configuration
```bash
# macOS/Linux
cp ~/Library/Application\ Support/Claude/claude_desktop_config.json ~/Library/Application\ Support/Claude/claude_desktop_config.json.backup

# Windows (PowerShell)
Copy-Item "$env:APPDATA\Claude\claude_desktop_config.json" "$env:APPDATA\Claude\claude_desktop_config.json.backup"
```

### 3. Update Configuration
Copy the contents of either `claude-desktop-mcp.json` or `claude-desktop-mcp-full.json` into your Claude Desktop configuration file.

### 4. Restart Claude Desktop
Close and restart Claude Desktop to load the new MCP server configuration.

## Configuration Options

### Environment Variables

| Variable | Description | Default | Required |
|----------|-------------|---------|----------|
| `TAIGA_TRANSPORT` | Transport mode (stdio or sse) | `stdio` | Yes |
| `TAIGA_API_URL` | Base URL for Taiga API | `https://project.ai-advantage.au/api/v1/` | Yes |
| `TAIGA_USERNAME` | Your Taiga username | - | Yes |
| `TAIGA_PASSWORD` | Your Taiga password | - | Yes |
| `LOG_LEVEL` | Logging level (DEBUG, INFO, WARNING, ERROR) | `INFO` | No |
| `SESSION_EXPIRY` | Session expiration time in seconds | `28800` (8 hours) | No |
| `REQUEST_TIMEOUT` | API request timeout in seconds | `30` | No |
| `MAX_CONNECTIONS` | Maximum HTTP connections | `10` | No |
| `MAX_KEEPALIVE_CONNECTIONS` | Max keepalive connections | `5` | No |
| `RATE_LIMIT_REQUESTS` | Max requests per minute | `100` | No |

## Available Tools

Once configured, you'll have access to 40+ Taiga management tools:

### Authentication
- `login` - Authenticate with Taiga
- `logout` - End session
- `session_status` - Check session validity

### Project Management
- `list_projects` - List all accessible projects
- `get_project` - Get project details
- `create_project` - Create new project
- `update_project` - Update existing project
- `delete_project` - Delete project

### User Story Management
- `list_user_stories` - List user stories in a project
- `create_user_story` - Create new user story
- `get_user_story` - Get user story details
- `update_user_story` - Update user story
- `delete_user_story` - Delete user story
- `assign_user_story_to_user` - Assign user story
- `unassign_user_story_from_user` - Unassign user story

### Task Management
- `list_tasks` - List tasks in a project
- `create_task` - Create new task
- `get_task` - Get task details
- `update_task` - Update task
- `delete_task` - Delete task
- `assign_task_to_user` - Assign task
- `unassign_task_from_user` - Unassign task

### Issue Management
- `list_issues` - List issues in a project
- `create_issue` - Create new issue
- `get_issue` - Get issue details
- `update_issue` - Update issue
- `delete_issue` - Delete issue
- `assign_issue_to_user` - Assign issue
- `unassign_issue_from_user` - Unassign issue
- `get_issue_statuses` - Get available issue statuses
- `get_issue_priorities` - Get issue priorities
- `get_issue_severities` - Get issue severities
- `get_issue_types` - Get issue types

### Epic Management
- `list_epics` - List epics in a project
- `create_epic` - Create new epic
- `get_epic` - Get epic details
- `update_epic` - Update epic
- `delete_epic` - Delete epic
- `assign_epic_to_user` - Assign epic
- `unassign_epic_from_user` - Unassign epic

### Milestone Management
- `list_milestones` - List milestones in a project
- `create_milestone` - Create new milestone

## Usage Examples

### 1. List All Projects
```
Show me all my Taiga projects
```

### 2. Create a New User Story
```
Create a new user story in the BOP Plus project with the subject "Implement user authentication" and assign it to me
```

### 3. Get Project Details
```
Show me details for the BOP Plus project including team members and current user stories
```

### 4. List Tasks
```
List all tasks in the BOP Plus project that are currently in progress
```

### 5. Create an Issue
```
Create a bug report in the BOP Plus project with high priority for the login functionality
```

## Troubleshooting

### Common Issues

1. **MCP Server Not Loading**
   - Verify the path to the pytaiga-mcp directory is correct
   - Ensure `uv` is installed and accessible
   - Check that the virtual environment exists

2. **Authentication Errors**
   - Verify your Taiga credentials are correct
   - Check that the API URL is accessible
   - Ensure your account has proper permissions

3. **Tool Not Available**
   - Restart Claude Desktop after configuration changes
   - Check the log level for error messages
   - Verify the session is still valid

### Debug Mode
To enable debug logging, change the `LOG_LEVEL` to `DEBUG`:

```json
"env": {
  "LOG_LEVEL": "DEBUG"
}
```

### Log Files
Logs are written to `taiga_mcp.log` in the pytaiga-mcp directory by default.

## Security Notes

- Your Taiga credentials are stored in the Claude Desktop configuration
- Consider using environment variables for sensitive data in production
- The session expires after 8 hours by default
- All API calls are made over HTTPS

## Support

For issues with the Taiga MCP server, check:
1. The log files for error messages
2. Your Taiga instance accessibility
3. Network connectivity
4. Credential validity

The MCP server provides comprehensive error messages to help diagnose issues.
