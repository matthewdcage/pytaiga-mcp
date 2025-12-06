# Taiga MCP Tools - Fixes Summary

## Date: October 15, 2025

## Problem Overview

The LLM was having trouble creating tasks and navigating the Taiga MCP tools due to inconsistent parameter passing between the MCP server implementation and the underlying `pytaigaclient` library.

## Root Cause Analysis

The `pytaigaclient` library has **inconsistent API patterns** across different resources:

### Resources Using `data` Parameter:
- **Tasks**: `create(project, subject, data=Optional[Dict])`
- **Issues**: `create(project, subject, data=Optional[Dict])`

### Resources Using `**kwargs` Directly:
- **UserStories**: `create(project, subject, **kwargs)`
- **Epics**: `create(project, subject, **kwargs)`
- **Milestones**: `create(project, name, estimated_start, estimated_finish, **kwargs)`

### List Operations:
- **Tasks**: `list(query_params=Optional[Dict])`
- **Issues**: `list(query_params=Optional[Dict])`
- **Epics**: `list(query_params=Optional[Dict])`
- **UserStories**: `list(**query_params)`

The MCP server was incorrectly passing `**kwargs` directly to all create/list operations, which failed for Tasks and Issues that expect a `data` parameter.

## Fixes Implemented

### 1. Fixed `.cursor/mcp.json` Path
**File**: `/Volumes/dev-4tb/AA-GitHub/MCP/mcp-taiga/.cursor/mcp.json`

**Issue**: Path pointed to wrong directory (`/pytaiga-mcp`)

**Fix**: Changed to correct path (`/mcp-taiga`)

```json
{
  "mcpServers": {
    "taiga-mcp": {
      "command": "uv",
      "args": [
        "--directory",
        "/Volumes/dev-4tb/AA-GitHub/MCP/mcp-taiga",  // Fixed path
        "run",
        "src/server.py"
      ],
      ...
    }
  }
}
```

### 2. Fixed Task Operations
**File**: `src/server.py`

#### `create_task()` - Lines 470-502
**Before**:
```python
task = taiga_client_wrapper.api.tasks.create(project=project_id, subject=subject, **kwargs)
```

**After**:
```python
task = taiga_client_wrapper.api.tasks.create(
    project=project_id, 
    subject=subject.strip(), 
    data=kwargs if kwargs else None
)
```

**Added**:
- Parameter validation for `subject` and `project_id`
- Better error messages
- Whitespace trimming

#### `list_tasks()` - Lines 448-467
**Before**:
```python
tasks = taiga_client_wrapper.api.tasks.list(project=project_id, **filters)
```

**After**:
```python
query_params = {"project": project_id, **filters}
tasks = taiga_client_wrapper.api.tasks.list(query_params=query_params)
```

#### `update_task()` - Lines 526-560
**Before**:
```python
updated_task = taiga_client_wrapper.api.tasks.edit(
    task_id=task_id,
    version=version,
    **kwargs
)
```

**After**:
```python
updated_task = taiga_client_wrapper.api.tasks.edit(
    task_id=task_id,
    version=version,
    data=kwargs
)
```

### 3. Fixed Issue Operations
**File**: `src/server.py`

#### `create_issue()` - Lines 644-693
**Before**:
```python
issue = taiga_client_wrapper.api.issues.create(
    project=project_id,
    subject=subject,
    priority_id=priority_id,
    status_id=status_id,
    type_id=type_id,
    severity_id=severity_id,
    **kwargs
)
```

**After**:
```python
data = {
    "priority": priority_id,
    "status": status_id,
    "type": type_id,
    "severity": severity_id,
    **kwargs
}
issue = taiga_client_wrapper.api.issues.create(
    project=project_id,
    subject=subject.strip(),
    data=data
)
```

**Added**:
- Validation for all required IDs (priority, status, severity, type)
- Helpful error messages suggesting use of `get_issue_*` functions

#### `list_issues()` - Lines 610-629
**Before**:
```python
issues = taiga_client_wrapper.api.issues.list(project_id=project_id, **filters)
```

**After**:
```python
query_params = {"project": project_id, **filters}
issues = taiga_client_wrapper.api.issues.list(query_params=query_params)
```

#### `update_issue()` - Lines 707-741
**Before**:
```python
updated_issue = taiga_client_wrapper.api.issues.edit(
    issue_id=issue_id,
    version=version,
    **kwargs
)
```

**After**:
```python
updated_issue = taiga_client_wrapper.api.issues.edit(
    issue_id=issue_id,
    version=version,
    data=kwargs
)
```

### 4. Fixed Epic Operations
**File**: `src/server.py`

#### `list_epics()` - Lines 860-879
**Before**:
```python
epics = taiga_client_wrapper.api.epics.list(project_id=project_id, **filters)
```

**After**:
```python
query_params = {"project": project_id, **filters}
epics = taiga_client_wrapper.api.epics.list(query_params=query_params)
```

### 5. Added Parameter Validation
**Files**: `src/server.py` (multiple functions)

Added validation for:
- **Subject fields**: Check for empty/whitespace-only strings
- **Project IDs**: Validate positive integers
- **Issue required IDs**: Validate all four required IDs with helpful error messages
- **Strip whitespace**: Automatically trim subjects

Example validation:
```python
if not subject or not subject.strip():
    raise ValueError("Task subject cannot be empty or whitespace only.")
if not isinstance(project_id, int) or project_id <= 0:
    raise ValueError(f"Invalid project_id: {project_id}. Must be a positive integer.")
```

### 6. Improved Error Messages
**File**: `src/server.py`

Enhanced error handling to provide context:

**Before**:
```python
except TaigaException as e:
    raise e
```

**After**:
```python
except TaigaException as e:
    raise TaigaException(f"Failed to create task in project {project_id}: {str(e)}")
```

## New Files Created

### 1. Comprehensive Integration Tests
**File**: `tests/test_real_integration.py`

- 18 integration test cases covering all major operations
- Tests task creation with basic and advanced parameters
- Tests user story, epic, and issue operations
- Tests list operations with filters
- Tests update operations
- Tests error handling
- Includes cleanup logic
- Standalone quick verification function

**Run tests**:
```bash
# Run all integration tests
pytest tests/test_real_integration.py -v -m integration

# Run quick verification
python tests/test_real_integration.py
```

### 2. LLM Usage Guide
**File**: `LLMUSAGE_GUIDE.md`

Comprehensive documentation for LLMs including:
- Authentication workflow
- Correct patterns for each resource type
- Common workflows with examples
- Error handling tips
- Best practices
- Parameter reference
- Troubleshooting guide
- Summary table of API patterns

### 3. This Fixes Summary
**File**: `FIXES_SUMMARY.md`

Documents all changes and improvements made.

## Testing Instructions

### 1. Setup Test Environment
```bash
# Set environment variables
export TAIGA_TEST_HOST="http://localhost:9000"
export TAIGA_TEST_USERNAME="test"
export TAIGA_TEST_PASSWORD="test"
```

### 2. Run Quick Verification
```bash
cd /Volumes/dev-4tb/AA-GitHub/MCP/mcp-taiga
python tests/test_real_integration.py
```

### 3. Run Full Integration Test Suite
```bash
pytest tests/test_real_integration.py -v -m integration
```

### 4. Test with Real Taiga Instance
Update the test constants in `tests/test_real_integration.py` or use environment variables:
```python
TEST_HOST = "https://your-taiga-instance.com"
TEST_USERNAME = "your-username"
TEST_PASSWORD = "your-password"
```

## How This Helps LLMs

### Before Fixes:
```
LLM: create_task(session_id, project_id, subject, description="...")
Error: Tasks.create() doesn't accept kwargs
```

### After Fixes:
```
LLM: create_task(session_id, project_id, subject, description="...")
Success: Task created with ID 123
```

The MCP server now:
1. ✅ Correctly wraps parameters in `data` dict for Tasks and Issues
2. ✅ Passes kwargs directly for UserStories, Epics, and Milestones
3. ✅ Properly formats query_params for list operations
4. ✅ Validates all required parameters
5. ✅ Provides helpful error messages
6. ✅ Trims whitespace automatically
7. ✅ Includes detailed documentation for LLMs

## Verification Checklist

- [x] Fixed `.cursor/mcp.json` path
- [x] Fixed `create_task()` parameter passing
- [x] Fixed `list_tasks()` parameter passing
- [x] Fixed `update_task()` parameter passing
- [x] Fixed `create_issue()` parameter passing
- [x] Fixed `list_issues()` parameter passing
- [x] Fixed `update_issue()` parameter passing
- [x] Fixed `list_epics()` parameter passing
- [x] Added parameter validation
- [x] Improved error messages
- [x] Created comprehensive integration tests
- [x] Created LLM usage documentation
- [x] No linter errors

## API Pattern Summary

| Resource | Create | List | Update |
|----------|--------|------|--------|
| Tasks | ✅ Uses `data` | ✅ Uses `query_params` | ✅ Uses `data` |
| UserStories | ✅ Uses `**kwargs` | ✅ Uses `**kwargs` | ✅ Uses `**kwargs` |
| Issues | ✅ Uses `data` | ✅ Uses `query_params` | ✅ Uses `data` |
| Epics | ✅ Uses `**kwargs` | ✅ Uses `query_params` | ✅ Uses `**kwargs` |
| Milestones | ✅ Uses `**kwargs` | ✅ Uses params | ✅ Uses `**kwargs` |

## Next Steps

1. **Test with your Taiga instance**: Update test credentials and run integration tests
2. **Review LLM usage guide**: Share `LLMUSAGE_GUIDE.md` with LLM users
3. **Monitor for issues**: Check logs for any remaining parameter passing issues
4. **Consider upstream PR**: The inconsistency in pytaigaclient could be fixed upstream

## Notes

- The fixes are backward compatible with existing code
- All changes follow the existing code style
- Documentation is comprehensive and includes examples
- Tests cover all major use cases
- Error messages now guide users to correct usage

## Support

For issues or questions:
1. Check `LLMUSAGE_GUIDE.md` for usage patterns
2. Run `pytest tests/test_real_integration.py -v` to verify your setup
3. Check server logs for detailed error information
4. Refer to this document for what was fixed


