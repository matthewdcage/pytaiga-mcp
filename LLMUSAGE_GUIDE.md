# LLM Usage Guide for Taiga MCP Tools

This guide explains how to correctly use the Taiga MCP tools when interacting with them via an LLM (Large Language Model) like Claude.

## Important Note on API Parameter Patterns

The underlying `pytaigaclient` library has **inconsistent parameter patterns** across different resources. This guide clarifies the correct usage for each operation.

## Authentication

### 1. Login
Always start by logging in to get a session ID:

```
Use the login tool with:
- host: "https://your-taiga-instance.com"
- username: "your-username"
- password: "your-password"

Returns: {"session_id": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"}
```

**Save this session_id** - you'll need it for all subsequent operations.

### 2. Session Management
- Check session status: `session_status(session_id)`
- Logout when done: `logout(session_id)`

## Creating Resources

### Tasks

**Correct Pattern:**
```
create_task(
    session_id="your-session-id",
    project_id=123,
    subject="Task title",
    description="Task description",  # Optional
    status=456,  # Optional status ID
    assigned_to=789  # Optional user ID
)
```

**Key Points:**
- Required: `session_id`, `project_id`, `subject`
- All other fields are optional and passed as keyword arguments
- The system handles wrapping kwargs into the `data` parameter internally

### User Stories

**Correct Pattern:**
```
create_user_story(
    session_id="your-session-id",
    project_id=123,
    subject="Story title",
    description="Story description",  # Optional
    milestone=456,  # Optional milestone ID
    assigned_to=789  # Optional user ID
)
```

**Key Points:**
- Required: `session_id`, `project_id`, `subject`
- Accepts kwargs directly (different from tasks!)

### Issues

**Correct Pattern:**
```
create_issue(
    session_id="your-session-id",
    project_id=123,
    subject="Issue title",
    priority_id=1,  # Required
    status_id=2,  # Required
    severity_id=3,  # Required
    type_id=4,  # Required
    description="Issue description",  # Optional
    assigned_to=789  # Optional user ID
)
```

**Key Points:**
- Required: `session_id`, `project_id`, `subject`, `priority_id`, `status_id`, `severity_id`, `type_id`
- Get available IDs using: `get_issue_priorities`, `get_issue_statuses`, `get_issue_severities`, `get_issue_types`

### Epics

**Correct Pattern:**
```
create_epic(
    session_id="your-session-id",
    project_id=123,
    subject="Epic title",
    description="Epic description",  # Optional
    assigned_to=789  # Optional user ID
)
```

**Key Points:**
- Required: `session_id`, `project_id`, `subject`
- Accepts kwargs directly (like user stories)

### Milestones (Sprints)

**Correct Pattern:**
```
create_milestone(
    session_id="your-session-id",
    project_id=123,
    name="Sprint 1",
    estimated_start="2025-01-01",  # Required, format: YYYY-MM-DD
    estimated_finish="2025-01-15"  # Required, format: YYYY-MM-DD
)
```

## Listing Resources

### General Pattern for Listing

Most list operations accept filters as keyword arguments. **The patterns differ by resource:**

#### Tasks (uses query_params wrapper):
```
list_tasks(
    session_id="your-session-id",
    project_id=123,
    status=456,  # Optional filter
    assigned_to=789  # Optional filter
)
```

#### User Stories (passes kwargs directly):
```
list_user_stories(
    session_id="your-session-id",
    project_id=123,
    milestone=456,  # Optional filter
    status=789  # Optional filter
)
```

#### Issues (uses query_params wrapper):
```
list_issues(
    session_id="your-session-id",
    project_id=123,
    status=456,  # Optional filter
    priority=789  # Optional filter
)
```

#### Epics (uses query_params wrapper):
```
list_epics(
    session_id="your-session-id",
    project_id=123,
    status=456  # Optional filter
)
```

## Updating Resources

### Update Pattern (with Version Control)

Taiga uses optimistic locking - you need the current version number to update:

```
update_task(
    session_id="your-session-id",
    task_id=123,
    subject="New title",  # Any fields to update
    description="New description"
)
```

**The system automatically:**
1. Fetches the current version
2. Includes it in the update request
3. Handles the `data` parameter wrapping for tasks/issues

**Same pattern for:**
- `update_user_story`
- `update_issue`
- `update_epic`
- `update_milestone`

## Common Workflows

### Workflow 1: Create a Task with Description

```
Step 1: Login
result = login(host="...", username="...", password="...")
session_id = result["session_id"]

Step 2: Get project ID
projects = list_projects(session_id=session_id)
project_id = projects[0]["id"]

Step 3: Create task
task = create_task(
    session_id=session_id,
    project_id=project_id,
    subject="Implement feature X",
    description="This task involves implementing feature X with the following requirements..."
)
```

### Workflow 2: Create an Issue with All Required Fields

```
Step 1: Login (as above)

Step 2: Get project ID (as above)

Step 3: Get issue metadata
priorities = get_issue_priorities(session_id=session_id, project_id=project_id)
statuses = get_issue_statuses(session_id=session_id, project_id=project_id)
severities = get_issue_severities(session_id=session_id, project_id=project_id)
types = get_issue_types(session_id=session_id, project_id=project_id)

Step 4: Use the first available IDs or select appropriate ones
issue = create_issue(
    session_id=session_id,
    project_id=project_id,
    subject="Bug in login form",
    priority_id=priorities[0]["id"],
    status_id=statuses[0]["id"],
    severity_id=severities[0]["id"],
    type_id=types[0]["id"],
    description="The login form doesn't validate email format"
)
```

### Workflow 3: Update a Task

```
Step 1: Get the task
task = get_task(session_id=session_id, task_id=123)

Step 2: Update it (version is handled automatically)
updated_task = update_task(
    session_id=session_id,
    task_id=123,
    subject="Updated title",
    description="Updated description"
)
```

## Error Handling

### Common Errors and Solutions

#### 1. "Invalid or expired session ID"
**Solution:** Login again to get a new session_id

#### 2. "Task subject cannot be empty"
**Solution:** Always provide a `subject` parameter when creating tasks, stories, issues, or epics

#### 3. "Could not determine version for task X"
**Solution:** The task/story/issue might not exist or might have been deleted

#### 4. API Error about required fields
**Solution:** For issues, ensure you provide all required IDs (priority, status, severity, type)

## Best Practices

1. **Always start with login** - Don't try to use operations without a valid session_id

2. **Get metadata first** - Before creating issues, get the available priorities, statuses, etc.

3. **Use descriptive subjects** - Make task/story/issue subjects clear and concise

4. **Handle cleanup** - Consider deleting test items after creating them

5. **Check return values** - All create operations return the created object with an `id` field

6. **Use appropriate filters** - When listing, use filters to narrow down results

## Parameter Reference

### Common Optional Parameters

- `description`: Text description (string)
- `assigned_to`: User ID to assign to (integer)
- `milestone`: Milestone/Sprint ID (integer)
- `status`: Status ID (integer)
- `tags`: Comma-separated string of tags

### Date Format
Always use ISO format: `YYYY-MM-DD` (e.g., "2025-10-15")

## Troubleshooting

### Issue: "kwargs not accepted"
This was a bug in earlier versions. If you see this:
1. Make sure you're using the latest version of the MCP tools
2. The system now correctly wraps parameters for tasks and issues

### Issue: "Parameter not recognized"
Check the tool description for required vs optional parameters. Some resources require specific IDs.

### Issue: "List returns empty"
This is normal if no items exist. Create some test items first, or check with different filters.

## Advanced Usage

### Assigning Users
```
# Get project members first
members = get_project_members(session_id=session_id, project_id=project_id)
user_id = members[0]["id"]

# Then assign
update_task(session_id=session_id, task_id=123, assigned_to=user_id)
```

### Working with Milestones
```
# List milestones
milestones = list_milestones(session_id=session_id, project_id=project_id)

# Create task in milestone
task = create_task(
    session_id=session_id,
    project_id=project_id,
    subject="Task in sprint",
    milestone=milestones[0]["id"]
)
```

### Filtering Lists
```
# Get only open tasks assigned to a specific user
tasks = list_tasks(
    session_id=session_id,
    project_id=project_id,
    assigned_to=user_id,
    status=open_status_id
)
```

## Summary of Key Differences

| Resource | Create Pattern | List Pattern | Update Pattern |
|----------|---------------|--------------|----------------|
| Tasks | kwargs → data | query_params | version + data |
| User Stories | kwargs direct | kwargs direct | version + kwargs |
| Issues | kwargs → data | query_params | version + data |
| Epics | kwargs direct | query_params | version + kwargs |
| Milestones | kwargs direct | params dict | version + kwargs |

**Note:** The MCP server handles these differences internally, so you just pass parameters naturally and the system does the right thing!


