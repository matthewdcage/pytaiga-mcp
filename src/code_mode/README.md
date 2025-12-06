# MCP Taiga - Code Execution Mode

This is the code execution mode implementation of the MCP Taiga server, following
Anthropic's [Code Execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp) pattern.

## Overview

Code Execution Mode achieves **96-98% context reduction** by:

1. **Progressive Disclosure**: Only 15 layer tools visible to LLM (vs 55+ domain tools)
2. **Sandboxed Execution**: Agent writes Python code that runs in secure sandbox
3. **Edge Processing**: Data filtering/aggregation happens in sandbox, not model context
4. **Skills Library**: Reusable code patterns saved and executed

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                       Layer 1: Discovery                      │
│         discover_tools_registry, search_tools_registry        │
│         list_tool_categories, get_tool_registry_stats         │
│    Purpose: Progressive tool disclosure, no context bloat     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                  Layer 2: Code Execution                      │
│                   execute_python_code                         │
│    Purpose: Agents write Python orchestrating MCP tools       │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                 Layer 3: Data Operations                      │
│    filter_data_records, aggregate_data_records,               │
│    transform_data_records, sort_data_records                  │
│    Purpose: Process large datasets at edge (no context)       │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│                 Layer 5: Skills & Learning                    │
│    save_code_skill, load_code_skill, list_code_skills,        │
│    execute_code_skill, delete_code_skill, get_code_skills_stats│
│    Purpose: Agents persist and reuse proven code patterns     │
└─────────────────────────────────────────────────────────────┘
```

## Tool Counts

| Category | Count | Details |
|----------|-------|---------|
| MCP-registered (Layer tools) | 15 | Visible to LLM |
| Domain tools (Catalog) | 55 | Callable via callMCPTool() only |
| **Total Available** | **70** | |

## Usage Example

### Traditional Mode (High Context)
```python
# Agent makes 10+ tool calls, each returning to context
projects = await list_projects()  # 50KB context
tasks = await list_tasks(project_id=1)  # 100KB context
# ... model processes all this data
# Total: 150KB+ tokens
```

### Code Execution Mode (Low Context)
```python
# Agent writes code, executes in sandbox
code = """
projects = await callMCPTool('list_projects', {'session_id': ''})
for p in projects[:3]:
    tasks = await callMCPTool('list_tasks', {
        'session_id': '', 
        'project_id': p['id']
    })
    completed = [t for t in tasks if t.get('is_closed')]
    print(f"{p['name']}: {len(completed)}/{len(tasks)} tasks done")
"""

result = execute_python_code(code)
# Model only sees: "Project A: 5/10 tasks done\nProject B: 3/8 tasks done..."
# Total: 2KB tokens (98% reduction!)
```

## Running the Server

### Code Execution Mode (Recommended)
```bash
python -m src.server_code_mode
# or
mcp-taiga-code-mode
```

### Traditional Mode (Original)
```bash
python -m src.server
# or
mcp-taiga
```

## Available Tools

### Layer 1: Discovery
- `discover_tools_registry(category, detail_level, limit)` - Browse tools by category
- `search_tools_registry(query, category, fuzzy, limit)` - Search tools by name/description
- `list_tool_categories()` - List all categories with counts
- `get_tool_registry_stats()` - Get registry statistics

### Layer 2: Execution
- `execute_python_code(code, max_iterations, timeout)` - Run Python in sandbox

### Layer 3: Data Operations
- `filter_data_records(records, filter_column, filter_value, operator)` - Filter data
- `aggregate_data_records(records, group_by, aggregate_field, aggregate_op)` - Aggregate
- `transform_data_records(records, field_mapping, include_null)` - Transform/extract fields
- `sort_data_records(records, sort_by, order, limit)` - Sort with optional limit

### Layer 5: Skills
- `save_code_skill(skill_id, name, description, code, tags, ...)` - Save reusable skill
- `load_code_skill(skill_id)` - Load skill code
- `list_code_skills(tags, search, author, limit, ...)` - List available skills
- `execute_code_skill(skill_id, parameters, ...)` - Execute saved skill
- `delete_code_skill(skill_id)` - Delete skill
- `get_code_skills_stats()` - Get skills statistics

### Domain Tools (via callMCPTool only)
- **Auth**: login, logout, session_status
- **Projects**: list_projects, create_project, get_project, update_project, delete_project, ...
- **User Stories**: list_user_stories, create_user_story, get_user_story, ...
- **Tasks**: list_tasks, create_task, get_task, update_task, delete_task, ...
- **Issues**: list_issues, create_issue, get_issue, update_issue, ...
- **Epics**: list_epics, create_epic, get_epic, update_epic, ...
- **Milestones**: list_milestones, create_milestone, get_milestone, ...
- **Members**: get_project_members, invite_project_user
- **Wiki**: list_wiki_pages, get_wiki_page

## Bug Fixes Implemented

This implementation incorporates all critical bug fixes from Anthropic's reference documentation:

| Bug | Description | Fix |
|-----|-------------|-----|
| #9 | Temp directory deleted after first execution | Fresh temp_dir per execution |
| #10 | SyntaxError: 'await' outside function | Async wrapper for user code |
| Deadlock | Monitor runs after subprocess | Parallel monitoring task |
| #3 | File collisions in multi-call | Unique ID per call (PID+UUID) |
| #6 | JSON serialization failures | Recursive JSON-safe conversion |
| #8 | Async/sync detection | Check iscoroutinefunction() |

## File Structure

```
src/code_mode/
├── __init__.py
├── README.md
├── tool_catalog.py          # Domain tools catalog (not MCP-registered)
├── layer1_discovery.py      # Discovery tools
├── layer2_execution.py      # Sandbox execution
├── layer3_data_ops.py       # Data operations
├── layer5_skills.py         # Skills management
├── models/
│   ├── __init__.py
│   ├── code_execution.py    # Execution models
│   ├── data_operations.py   # Data op models
│   ├── discovery.py         # Discovery models
│   └── skills.py            # Skill models
└── services/
    ├── __init__.py
    └── skills_service.py    # Skill persistence
```

## Configuration

Environment variables for auto-login:
```bash
export TAIGA_API_URL="https://your-taiga-instance.com"
export TAIGA_USERNAME="your_username"
export TAIGA_PASSWORD="your_password"
```

## References

- [Anthropic: Code Execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp)
- [MCP Specification](https://modelcontextprotocol.io)
- [FastMCP](https://github.com/jlowin/fastmcp)

