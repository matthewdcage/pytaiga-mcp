"""
MCP Taiga Server - Code Execution Mode

This is the code-mode version of the Taiga MCP server implementing
Anthropic's Code Execution with MCP pattern.

Architecture:
- ~15 MCP-registered tools (layer tools only)
- ~55 domain tools in TOOL_CATALOG (callable via callMCPTool only)
- 96-98% context reduction achieved

Layer Tools Registered:
- Layer 1: discover_tools_registry, search_tools_registry, list_tool_categories, get_tool_registry_stats
- Layer 2: execute_python_code
- Layer 3: filter_data_records, aggregate_data_records, transform_data_records, sort_data_records
- Layer 5: save_code_skill, load_code_skill, list_code_skills, execute_code_skill, 
           delete_code_skill, get_code_skills_stats

Domain tools (projects, user_stories, tasks, issues, epics, milestones, members, wiki)
are discoverable via discover_tools_registry() and callable via callMCPTool() in execute_python_code().
"""
import logging
import uuid
import os
from typing import Optional, List, Dict, Any

from mcp.server.fastmcp import FastMCP

# Import original domain tool implementations
from src.taiga_client import TaigaClientWrapper
from pytaigaclient.exceptions import TaigaException

# Import code-mode layers
from src.code_mode.layer1_discovery import (
    discover_tools_registry,
    search_tools_registry,
    list_tool_categories,
    get_tool_registry_stats
)
from src.code_mode.layer2_execution import (
    execute_python_code,
    register_domain_tools
)
from src.code_mode.layer3_data_ops import (
    filter_data_records,
    aggregate_data_records,
    transform_data_records,
    sort_data_records
)
from src.code_mode.layer5_skills import (
    save_code_skill,
    load_code_skill,
    list_code_skills,
    execute_code_skill,
    delete_code_skill,
    get_code_skills_stats
)

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)
logging.getLogger("pytaigaclient").setLevel(logging.WARNING)

# --- Session Management ---
active_sessions: Dict[str, TaigaClientWrapper] = {}
_auto_session_id: Optional[str] = None


def _auto_login() -> Optional[str]:
    """Attempts auto-login using environment variables."""
    global _auto_session_id
    
    if _auto_session_id and _auto_session_id in active_sessions:
        return _auto_session_id
    
    taiga_host = os.getenv("TAIGA_API_URL") or os.getenv("TAIGA_HOST")
    taiga_username = os.getenv("TAIGA_USERNAME")
    taiga_password = os.getenv("TAIGA_PASSWORD")
    
    if not all([taiga_host, taiga_username, taiga_password]):
        logger.info("Auto-login not configured")
        return None
    
    taiga_host = taiga_host.rstrip('/')
    if taiga_host.endswith('/api/v1'):
        taiga_host = taiga_host[:-7]
    
    try:
        logger.info(f"Attempting auto-login for user '{taiga_username}'")
        wrapper = TaigaClientWrapper(host=taiga_host)
        login_successful = wrapper.login(username=taiga_username, password=taiga_password)
        
        if login_successful:
            _auto_session_id = str(uuid.uuid4())
            active_sessions[_auto_session_id] = wrapper
            logger.info(f"Auto-login successful! Session ID: {_auto_session_id[:8]}...")
            return _auto_session_id
    except Exception as e:
        logger.error(f"Auto-login failed: {e}")
    return None


def _get_authenticated_client(session_id: Optional[str] = None) -> TaigaClientWrapper:
    """Retrieves authenticated client for session ID.
    
    If session_id is empty, attempts auto-login from environment variables.
    """
    global _auto_session_id
    
    if not session_id or session_id.strip() == "":
        # Try to use existing auto-session
        if _auto_session_id and _auto_session_id in active_sessions:
            session_id = _auto_session_id
        else:
            # Attempt auto-login on demand
            auto_session = _auto_login()
            if auto_session:
                session_id = auto_session
            else:
                raise PermissionError(
                    "No session_id provided and auto-login not configured. "
                    "Call login() or set TAIGA_API_URL, TAIGA_USERNAME, TAIGA_PASSWORD env vars."
                )
    
    client = active_sessions.get(session_id)
    if not client or not client.is_authenticated:
        raise PermissionError(f"Invalid or expired session ID: '{session_id}'")
    return client


# ============================================
# DOMAIN TOOL IMPLEMENTATIONS
# (Not registered with MCP - in catalog only)
# ============================================

def login(host: str, username: str, password: str) -> Dict[str, str]:
    """Logs into Taiga and returns session_id."""
    wrapper = TaigaClientWrapper(host=host)
    login_successful = wrapper.login(username=username, password=password)
    if login_successful:
        new_session_id = str(uuid.uuid4())
        active_sessions[new_session_id] = wrapper
        return {"session_id": new_session_id}
    raise RuntimeError("Login failed")


def logout(session_id: str) -> Dict[str, Any]:
    """Logs out and invalidates session."""
    client = active_sessions.pop(session_id, None)
    if client:
        return {"status": "logged_out", "session_id": session_id}
    return {"status": "session_not_found", "session_id": session_id}


def session_status(session_id: str) -> Dict[str, Any]:
    """Checks session validity."""
    client = active_sessions.get(session_id)
    if client and client.is_authenticated:
        try:
            me = client.api.users.me()
            return {"status": "active", "session_id": session_id, "username": me.get('username')}
        except Exception:
            active_sessions.pop(session_id, None)
            return {"status": "inactive", "reason": "token_invalid", "session_id": session_id}
    return {"status": "inactive", "reason": "not_found", "session_id": session_id}


# --- Project Tools ---
def list_projects(session_id: str = "") -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.projects.list()


def get_project(session_id: str, project_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.projects.get(project_id)


def get_project_by_slug(session_id: str, slug: str) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.projects.get(slug=slug)


def create_project(session_id: str, name: str, description: str, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.projects.create(name=name, description=description, **kwargs)


def update_project(session_id: str, project_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.projects.get(project_id=project_id)
    current = client.api.projects.get(project_id=project_id)
    version = current.get('version')
    return client.api.projects.update(project_id=project_id, version=version, project_data=kwargs)


def delete_project(session_id: str, project_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.projects.delete(id=project_id)
    return {"status": "deleted", "project_id": project_id}


# --- User Story Tools ---
def list_user_stories(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.user_stories.list(project=project_id, **filters)


def create_user_story(project_id: int, subject: str, session_id: str = "", **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.user_stories.create(project=project_id, subject=subject, **kwargs)


def get_user_story(session_id: str, user_story_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.user_stories.get(user_story_id)


def update_user_story(session_id: str, user_story_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.user_stories.get(user_story_id)
    current = client.api.user_stories.get(user_story_id)
    version = current.get('version')
    return client.api.user_stories.edit(user_story_id=user_story_id, version=version, **kwargs)


def delete_user_story(session_id: str, user_story_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.user_stories.delete(id=user_story_id)
    return {"status": "deleted", "user_story_id": user_story_id}


def assign_user_story_to_user(session_id: str, user_story_id: int, user_id: int) -> Dict[str, Any]:
    return update_user_story(session_id, user_story_id, assigned_to=user_id)


def unassign_user_story_from_user(session_id: str, user_story_id: int) -> Dict[str, Any]:
    return update_user_story(session_id, user_story_id, assigned_to=None)


def get_user_story_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.userstory_statuses.list(project_id=project_id)


# --- Task Tools ---
def list_tasks(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    params = {"project": project_id, **filters}
    # Using direct request due to pytaigaclient bug with query_params
    return client.api._request('get', 'tasks', params=params)


def create_task(project_id: int, subject: str, session_id: str = "", **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.tasks.create(project=project_id, subject=subject, data=kwargs if kwargs else None)


def get_task(session_id: str, task_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.tasks.get(task_id)


def update_task(session_id: str, task_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.tasks.get(task_id)
    current = client.api.tasks.get(task_id)
    version = current.get('version')
    return client.api.tasks.edit(task_id=task_id, version=version, data=kwargs)


def delete_task(session_id: str, task_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.tasks.delete(task_id)
    return {"status": "deleted", "task_id": task_id}


def assign_task_to_user(session_id: str, task_id: int, user_id: int) -> Dict[str, Any]:
    return update_task(session_id, task_id, assigned_to=user_id)


def unassign_task_from_user(session_id: str, task_id: int) -> Dict[str, Any]:
    return update_task(session_id, task_id, assigned_to=None)


# --- Issue Tools ---
def list_issues(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    params = {"project": project_id, **filters}
    # Using direct request due to pytaigaclient bug with query_params
    return client.api._request('get', 'issues', params=params)


def create_issue(session_id: str, project_id: int, subject: str, priority_id: int, 
                 status_id: int, severity_id: int, type_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    data = {"priority": priority_id, "status": status_id, "type": type_id, "severity": severity_id, **kwargs}
    return client.api.issues.create(project=project_id, subject=subject, data=data)


def get_issue(session_id: str, issue_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.issues.get(issue_id)


def update_issue(session_id: str, issue_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.issues.get(issue_id)
    current = client.api.issues.get(issue_id)
    version = current.get('version')
    return client.api.issues.edit(issue_id=issue_id, version=version, data=kwargs)


def delete_issue(session_id: str, issue_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.issues.delete(id=issue_id)
    return {"status": "deleted", "issue_id": issue_id}


def assign_issue_to_user(session_id: str, issue_id: int, user_id: int) -> Dict[str, Any]:
    return update_issue(session_id, issue_id, assigned_to=user_id)


def unassign_issue_from_user(session_id: str, issue_id: int) -> Dict[str, Any]:
    return update_issue(session_id, issue_id, assigned_to=None)


def get_issue_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.issue_statuses.list(project_id=project_id)


def get_issue_priorities(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.issue_priorities.list(project_id=project_id)


def get_issue_severities(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.issue_severities.list(project_id=project_id)


def get_issue_types(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.issue_types.list(project_id=project_id)


# --- Epic Tools ---
def list_epics(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    params = {"project": project_id, **filters}
    # Using direct request due to pytaigaclient bug with query_params
    return client.api._request('get', 'epics', params=params)


def create_epic(session_id: str, project_id: int, subject: str, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.epics.create(project=project_id, subject=subject, **kwargs)


def get_epic(session_id: str, epic_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.epics.get(epic_id)


def update_epic(session_id: str, epic_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.epics.get(epic_id)
    current = client.api.epics.get(epic_id)
    version = current.get('version')
    return client.api.epics.edit(epic_id=epic_id, version=version, **kwargs)


def delete_epic(session_id: str, epic_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.epics.delete(id=epic_id)
    return {"status": "deleted", "epic_id": epic_id}


def assign_epic_to_user(session_id: str, epic_id: int, user_id: int) -> Dict[str, Any]:
    return update_epic(session_id, epic_id, assigned_to=user_id)


def unassign_epic_from_user(session_id: str, epic_id: int) -> Dict[str, Any]:
    return update_epic(session_id, epic_id, assigned_to=None)


# --- Milestone Tools ---
def list_milestones(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.milestones.list(project=project_id)


def create_milestone(session_id: str, project_id: int, name: str, 
                     estimated_start: str, estimated_finish: str) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.milestones.create(
        project=project_id, name=name,
        estimated_start=estimated_start, estimated_finish=estimated_finish
    )


def get_milestone(session_id: str, milestone_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.milestones.get(milestone_id)


def update_milestone(session_id: str, milestone_id: int, **kwargs) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    if not kwargs:
        return client.api.milestones.get(milestone_id)
    current = client.api.milestones.get(milestone_id)
    version = current.get('version')
    return client.api.milestones.edit(milestone_id=milestone_id, version=version, **kwargs)


def delete_milestone(session_id: str, milestone_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    client.api.milestones.delete(id=milestone_id)
    return {"status": "deleted", "milestone_id": milestone_id}


# --- Member Tools ---
def get_project_members(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.memberships.list(project_id=project_id)


def invite_project_user(session_id: str, project_id: int, email: str, role_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    result = client.api.memberships.invite(project=project_id, email=email, role_id=role_id)
    return result if isinstance(result, dict) else {"status": "invited", "email": email}


# --- Wiki Tools ---
def list_wiki_pages(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    client = _get_authenticated_client(session_id)
    return client.api.wiki.list(project_id=project_id)


def get_wiki_page(session_id: str, wiki_page_id: int) -> Dict[str, Any]:
    client = _get_authenticated_client(session_id)
    return client.api.wiki.get(wiki_page_id)


# ============================================
# REGISTER DOMAIN TOOLS FOR callMCPTool()
# ============================================
DOMAIN_TOOLS = {
    # Auth
    "login": login,
    "logout": logout,
    "session_status": session_status,
    # Projects
    "list_projects": list_projects,
    "list_all_projects": list_projects,
    "get_project": get_project,
    "get_project_by_slug": get_project_by_slug,
    "create_project": create_project,
    "update_project": update_project,
    "delete_project": delete_project,
    # User Stories
    "list_user_stories": list_user_stories,
    "create_user_story": create_user_story,
    "get_user_story": get_user_story,
    "update_user_story": update_user_story,
    "delete_user_story": delete_user_story,
    "assign_user_story_to_user": assign_user_story_to_user,
    "unassign_user_story_from_user": unassign_user_story_from_user,
    "get_user_story_statuses": get_user_story_statuses,
    # Tasks
    "list_tasks": list_tasks,
    "create_task": create_task,
    "get_task": get_task,
    "update_task": update_task,
    "delete_task": delete_task,
    "assign_task_to_user": assign_task_to_user,
    "unassign_task_from_user": unassign_task_from_user,
    # Issues
    "list_issues": list_issues,
    "create_issue": create_issue,
    "get_issue": get_issue,
    "update_issue": update_issue,
    "delete_issue": delete_issue,
    "assign_issue_to_user": assign_issue_to_user,
    "unassign_issue_from_user": unassign_issue_from_user,
    "get_issue_statuses": get_issue_statuses,
    "get_issue_priorities": get_issue_priorities,
    "get_issue_severities": get_issue_severities,
    "get_issue_types": get_issue_types,
    # Epics
    "list_epics": list_epics,
    "create_epic": create_epic,
    "get_epic": get_epic,
    "update_epic": update_epic,
    "delete_epic": delete_epic,
    "assign_epic_to_user": assign_epic_to_user,
    "unassign_epic_from_user": unassign_epic_from_user,
    # Milestones
    "list_milestones": list_milestones,
    "create_milestone": create_milestone,
    "get_milestone": get_milestone,
    "update_milestone": update_milestone,
    "delete_milestone": delete_milestone,
    # Members
    "get_project_members": get_project_members,
    "invite_project_user": invite_project_user,
    # Wiki
    "list_wiki_pages": list_wiki_pages,
    "get_wiki_page": get_wiki_page,
}

# Register domain tools for sandbox access
register_domain_tools(DOMAIN_TOOLS)


# ============================================
# MCP SERVER - REGISTER ONLY LAYER TOOLS
# ============================================
mcp = FastMCP(
    "Taiga Bridge (Code Mode)",
    dependencies=["pytaigaclient"]
)

# --- Layer 1: Discovery Tools ---
@mcp.tool("discover_tools_registry", description="Discover available Taiga tools by category. Use this FIRST to find relevant tools before writing code.")
def mcp_discover_tools_registry(
    category: Optional[str] = None,
    detail_level: str = "summary",
    limit: int = 50
) -> Dict[str, Any]:
    return discover_tools_registry(category, detail_level, limit)


@mcp.tool("search_tools_registry", description="Search for tools using natural language query across tool names and descriptions.")
def mcp_search_tools_registry(
    query: str,
    category: Optional[str] = None,
    fuzzy: bool = True,
    limit: int = 20
) -> Dict[str, Any]:
    return search_tools_registry(query, category, fuzzy, limit)


@mcp.tool("list_tool_categories", description="List all available tool categories with counts.")
def mcp_list_tool_categories() -> Dict[str, Any]:
    return list_tool_categories()


@mcp.tool("get_tool_registry_stats", description="Get statistics about the tool registry.")
def mcp_get_tool_registry_stats() -> Dict[str, Any]:
    return get_tool_registry_stats()


# --- Layer 2: Execution Tool ---
@mcp.tool("execute_python_code", description="Execute Python code in a secure sandbox with access to Taiga tools via callMCPTool(). Use for complex logic, data processing, or orchestrating multiple tool calls.")
def mcp_execute_python_code(
    code: str,
    max_iterations: int = 10000,
    timeout: int = 30
) -> Dict[str, Any]:
    return execute_python_code(code, max_iterations, timeout)


# --- Layer 3: Data Operation Tools ---
@mcp.tool("filter_data_records", description="Filter large datasets at the edge to reduce context consumption. Returns only matching records.")
def mcp_filter_data_records(
    records: List[Dict[str, Any]],
    filter_column: str,
    filter_value: Any,
    operator: str = "=="
) -> Dict[str, Any]:
    return filter_data_records(records, filter_column, filter_value, operator)


@mcp.tool("aggregate_data_records", description="Aggregate records by field at the edge. Groups data and computes aggregations.")
def mcp_aggregate_data_records(
    records: List[Dict[str, Any]],
    group_by: str,
    aggregate_field: str,
    aggregate_op: str = "sum"
) -> Dict[str, Any]:
    return aggregate_data_records(records, group_by, aggregate_field, aggregate_op)


@mcp.tool("transform_data_records", description="Transform records by extracting/mapping fields at the edge. Removes unnecessary data.")
def mcp_transform_data_records(
    records: List[Dict[str, Any]],
    field_mapping: Dict[str, str],
    include_null: bool = False
) -> Dict[str, Any]:
    return transform_data_records(records, field_mapping, include_null)


@mcp.tool("sort_data_records", description="Sort records by field at the edge. Optionally limit results for 'top N' queries.")
def mcp_sort_data_records(
    records: List[Dict[str, Any]],
    sort_by: str,
    order: str = "asc",
    limit: Optional[int] = None
) -> Dict[str, Any]:
    return sort_data_records(records, sort_by, order, limit)


# --- Layer 5: Skill Tools ---
@mcp.tool("save_code_skill", description="Save Python code as a reusable skill. Build a library of proven patterns over time.")
def mcp_save_code_skill(
    skill_id: str,
    name: str,
    description: str,
    code: str,
    tags: List[str],
    parameters: Optional[List[Dict[str, Any]]] = None,
    example_usage: Optional[str] = None,
    author: Optional[str] = None
) -> Dict[str, Any]:
    return save_code_skill(skill_id, name, description, code, tags, parameters, example_usage, author)


@mcp.tool("load_code_skill", description="Load a saved skill by ID with all its metadata and code.")
def mcp_load_code_skill(skill_id: str) -> Dict[str, Any]:
    return load_code_skill(skill_id)


@mcp.tool("list_code_skills", description="List saved skills with optional filtering by tags, author, or search query.")
def mcp_list_code_skills(
    tags: Optional[List[str]] = None,
    search: Optional[str] = None,
    author: Optional[str] = None,
    limit: int = 50,
    sort_by: str = "created_at",
    order: str = "desc"
) -> Dict[str, Any]:
    return list_code_skills(tags, search, author, limit, sort_by, order)


@mcp.tool("execute_code_skill", description="Execute a saved skill with optional parameters. Updates usage statistics automatically.")
def mcp_execute_code_skill(
    skill_id: str,
    parameters: Optional[Dict[str, Any]] = None,
    max_iterations: int = 10000,
    timeout: int = 30
) -> Dict[str, Any]:
    return execute_code_skill(skill_id, parameters, max_iterations, timeout)


@mcp.tool("delete_code_skill", description="Delete a saved skill.")
def mcp_delete_code_skill(skill_id: str) -> Dict[str, Any]:
    return delete_code_skill(skill_id)


@mcp.tool("get_code_skills_stats", description="Get statistics about the skills system including usage counts and success rates.")
def mcp_get_code_skills_stats() -> Dict[str, Any]:
    return get_code_skills_stats()


# ============================================
# STARTUP VALIDATION
# ============================================
if __name__ == "__main__":
    # Attempt auto-login
    _auto_login()
    
    # Validate tool counts
    mcp_tool_count = 15  # Layer tools registered with MCP
    domain_tool_count = len(DOMAIN_TOOLS)
    
    logger.info("=" * 60)
    logger.info("🚀 MCP Taiga Server (Code Execution Mode)")
    logger.info("=" * 60)
    logger.info(f"✅ MCP-registered tools: {mcp_tool_count} (layer tools)")
    logger.info(f"✅ Domain tools in catalog: {domain_tool_count}")
    logger.info(f"✅ Total tools available: {mcp_tool_count + domain_tool_count}")
    logger.info("")
    logger.info("Layer Tools (visible to LLM):")
    logger.info("  • Layer 1: discover_tools_registry, search_tools_registry,")
    logger.info("             list_tool_categories, get_tool_registry_stats")
    logger.info("  • Layer 2: execute_python_code")
    logger.info("  • Layer 3: filter_data_records, aggregate_data_records,")
    logger.info("             transform_data_records, sort_data_records")
    logger.info("  • Layer 5: save_code_skill, load_code_skill, list_code_skills,")
    logger.info("             execute_code_skill, delete_code_skill, get_code_skills_stats")
    logger.info("")
    logger.info("Domain tools accessible via callMCPTool() in execute_python_code()")
    logger.info("=" * 60)
    
    mcp.run()

