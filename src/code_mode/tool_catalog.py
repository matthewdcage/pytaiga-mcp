"""
Tool Catalog for Taiga MCP Code Execution Mode

This catalog contains ALL domain tools (Taiga API operations).
These tools are NOT registered as MCP tools - they are only callable
via callMCPTool() within execute_python_code().

This follows Anthropic's Code Execution with MCP pattern for:
- 96-98% context reduction (14 layer tools vs 60+ domain tools)
- Progressive disclosure via discovery tools
- Tool orchestration via sandboxed code execution
"""
from typing import Dict, Any, Callable, Optional
import logging

logger = logging.getLogger(__name__)


def get_tool_catalog() -> Dict[str, Dict[str, Dict[str, Any]]]:
    """
    Build and return the complete tool catalog.
    
    Returns tools organized by category with metadata and function references.
    Function references are resolved lazily to avoid circular imports.
    
    Structure:
    {
        "category_name": {
            "tool_name": {
                "name": "tool_name",
                "description": "What the tool does",
                "function": actual_function_reference,
                "parameters": {
                    "param_name": {
                        "type": "string|int|bool|dict|list",
                        "description": "Param description",
                        "required": True/False,
                        "default": value (optional)
                    }
                },
                "returns": "Description of return value"
            }
        }
    }
    """
    
    TOOL_CATALOG = {
        # ============================================
        # AUTHENTICATION TOOLS
        # ============================================
        "auth": {
            "login": {
                "name": "login",
                "description": "Logs into a Taiga instance using username/password and returns a session_id for subsequent authenticated calls.",
                "parameters": {
                    "host": {"type": "string", "description": "The URL of the Taiga instance (e.g., 'https://tree.taiga.io')", "required": True},
                    "username": {"type": "string", "description": "The Taiga username", "required": True},
                    "password": {"type": "string", "description": "The Taiga password", "required": True}
                },
                "returns": "Dictionary containing the session_id upon successful login"
            },
            "logout": {
                "name": "logout",
                "description": "Invalidates the current session_id.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID to invalidate", "required": True}
                },
                "returns": "Status dictionary indicating logout result"
            },
            "session_status": {
                "name": "session_status",
                "description": "Checks if the provided session_id is currently active and valid.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID to check", "required": True}
                },
                "returns": "Status dictionary with session validity information"
            }
        },
        
        # ============================================
        # PROJECT TOOLS
        # ============================================
        "projects": {
            "list_projects": {
                "name": "list_projects",
                "description": "Lists projects accessible to the user. Optional session_id (uses auto-login if not provided).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID (optional, uses auto-login if empty)", "required": False, "default": ""}
                },
                "returns": "List of project dictionaries"
            },
            "list_all_projects": {
                "name": "list_all_projects",
                "description": "Lists all projects visible to the user (requires admin privileges for full list).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True}
                },
                "returns": "List of all visible project dictionaries"
            },
            "get_project": {
                "name": "get_project",
                "description": "Gets detailed information about a specific project by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "Project details dictionary"
            },
            "get_project_by_slug": {
                "name": "get_project_by_slug",
                "description": "Gets detailed information about a specific project by its slug.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "slug": {"type": "string", "description": "Project slug", "required": True}
                },
                "returns": "Project details dictionary"
            },
            "create_project": {
                "name": "create_project",
                "description": "Creates a new project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "name": {"type": "string", "description": "Project name", "required": True},
                    "description": {"type": "string", "description": "Project description", "required": True}
                },
                "returns": "Created project dictionary"
            },
            "update_project": {
                "name": "update_project",
                "description": "Updates details of an existing project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID to update", "required": True}
                },
                "returns": "Updated project dictionary"
            },
            "delete_project": {
                "name": "delete_project",
                "description": "Deletes a project by its ID. This is irreversible.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID to delete", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            }
        },
        
        # ============================================
        # USER STORY TOOLS
        # ============================================
        "user_stories": {
            "list_user_stories": {
                "name": "list_user_stories",
                "description": "Lists user stories within a specific project, optionally filtered.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of user story dictionaries"
            },
            "create_user_story": {
                "name": "create_user_story",
                "description": "Creates a new user story within a project. Optional session_id (uses auto-login if not provided).",
                "parameters": {
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "subject": {"type": "string", "description": "User story subject/title", "required": True},
                    "session_id": {"type": "string", "description": "Session ID (optional)", "required": False, "default": ""}
                },
                "returns": "Created user story dictionary"
            },
            "get_user_story": {
                "name": "get_user_story",
                "description": "Gets detailed information about a specific user story by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "user_story_id": {"type": "integer", "description": "User story ID", "required": True}
                },
                "returns": "User story details dictionary"
            },
            "update_user_story": {
                "name": "update_user_story",
                "description": "Updates details of an existing user story.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "user_story_id": {"type": "integer", "description": "User story ID", "required": True}
                },
                "returns": "Updated user story dictionary"
            },
            "delete_user_story": {
                "name": "delete_user_story",
                "description": "Deletes a user story by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "user_story_id": {"type": "integer", "description": "User story ID", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            },
            "assign_user_story_to_user": {
                "name": "assign_user_story_to_user",
                "description": "Assigns a specific user story to a specific user.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "user_story_id": {"type": "integer", "description": "User story ID", "required": True},
                    "user_id": {"type": "integer", "description": "User ID to assign to", "required": True}
                },
                "returns": "Updated user story dictionary"
            },
            "unassign_user_story_from_user": {
                "name": "unassign_user_story_from_user",
                "description": "Unassigns a specific user story (sets assigned user to null).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "user_story_id": {"type": "integer", "description": "User story ID", "required": True}
                },
                "returns": "Updated user story dictionary"
            },
            "get_user_story_statuses": {
                "name": "get_user_story_statuses",
                "description": "Lists the available statuses for user stories within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of status dictionaries"
            }
        },
        
        # ============================================
        # TASK TOOLS
        # ============================================
        "tasks": {
            "list_tasks": {
                "name": "list_tasks",
                "description": "Lists tasks within a specific project, optionally filtered.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of task dictionaries"
            },
            "create_task": {
                "name": "create_task",
                "description": "Creates a new task within a project. Optional session_id (uses auto-login if not provided).",
                "parameters": {
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "subject": {"type": "string", "description": "Task subject/title", "required": True},
                    "session_id": {"type": "string", "description": "Session ID (optional)", "required": False, "default": ""}
                },
                "returns": "Created task dictionary"
            },
            "get_task": {
                "name": "get_task",
                "description": "Gets detailed information about a specific task by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "task_id": {"type": "integer", "description": "Task ID", "required": True}
                },
                "returns": "Task details dictionary"
            },
            "update_task": {
                "name": "update_task",
                "description": "Updates details of an existing task.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "task_id": {"type": "integer", "description": "Task ID", "required": True}
                },
                "returns": "Updated task dictionary"
            },
            "delete_task": {
                "name": "delete_task",
                "description": "Deletes a task by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "task_id": {"type": "integer", "description": "Task ID", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            },
            "assign_task_to_user": {
                "name": "assign_task_to_user",
                "description": "Assigns a specific task to a specific user.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "task_id": {"type": "integer", "description": "Task ID", "required": True},
                    "user_id": {"type": "integer", "description": "User ID to assign to", "required": True}
                },
                "returns": "Updated task dictionary"
            },
            "unassign_task_from_user": {
                "name": "unassign_task_from_user",
                "description": "Unassigns a specific task (sets assigned user to null).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "task_id": {"type": "integer", "description": "Task ID", "required": True}
                },
                "returns": "Updated task dictionary"
            }
        },
        
        # ============================================
        # ISSUE TOOLS
        # ============================================
        "issues": {
            "list_issues": {
                "name": "list_issues",
                "description": "Lists issues within a specific project, optionally filtered.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of issue dictionaries"
            },
            "create_issue": {
                "name": "create_issue",
                "description": "Creates a new issue within a project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "subject": {"type": "string", "description": "Issue subject/title", "required": True},
                    "priority_id": {"type": "integer", "description": "Priority ID", "required": True},
                    "status_id": {"type": "integer", "description": "Status ID", "required": True},
                    "severity_id": {"type": "integer", "description": "Severity ID", "required": True},
                    "type_id": {"type": "integer", "description": "Issue type ID", "required": True}
                },
                "returns": "Created issue dictionary"
            },
            "get_issue": {
                "name": "get_issue",
                "description": "Gets detailed information about a specific issue by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "issue_id": {"type": "integer", "description": "Issue ID", "required": True}
                },
                "returns": "Issue details dictionary"
            },
            "update_issue": {
                "name": "update_issue",
                "description": "Updates details of an existing issue.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "issue_id": {"type": "integer", "description": "Issue ID", "required": True}
                },
                "returns": "Updated issue dictionary"
            },
            "delete_issue": {
                "name": "delete_issue",
                "description": "Deletes an issue by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "issue_id": {"type": "integer", "description": "Issue ID", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            },
            "assign_issue_to_user": {
                "name": "assign_issue_to_user",
                "description": "Assigns a specific issue to a specific user.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "issue_id": {"type": "integer", "description": "Issue ID", "required": True},
                    "user_id": {"type": "integer", "description": "User ID to assign to", "required": True}
                },
                "returns": "Updated issue dictionary"
            },
            "unassign_issue_from_user": {
                "name": "unassign_issue_from_user",
                "description": "Unassigns a specific issue (sets assigned user to null).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "issue_id": {"type": "integer", "description": "Issue ID", "required": True}
                },
                "returns": "Updated issue dictionary"
            },
            "get_issue_statuses": {
                "name": "get_issue_statuses",
                "description": "Lists the available statuses for issues within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of status dictionaries"
            },
            "get_issue_priorities": {
                "name": "get_issue_priorities",
                "description": "Lists the available priorities for issues within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of priority dictionaries"
            },
            "get_issue_severities": {
                "name": "get_issue_severities",
                "description": "Lists the available severities for issues within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of severity dictionaries"
            },
            "get_issue_types": {
                "name": "get_issue_types",
                "description": "Lists the available types for issues within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of type dictionaries"
            }
        },
        
        # ============================================
        # EPIC TOOLS
        # ============================================
        "epics": {
            "list_epics": {
                "name": "list_epics",
                "description": "Lists epics within a specific project, optionally filtered.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of epic dictionaries"
            },
            "create_epic": {
                "name": "create_epic",
                "description": "Creates a new epic within a project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "subject": {"type": "string", "description": "Epic subject/title", "required": True}
                },
                "returns": "Created epic dictionary"
            },
            "get_epic": {
                "name": "get_epic",
                "description": "Gets detailed information about a specific epic by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "epic_id": {"type": "integer", "description": "Epic ID", "required": True}
                },
                "returns": "Epic details dictionary"
            },
            "update_epic": {
                "name": "update_epic",
                "description": "Updates details of an existing epic.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "epic_id": {"type": "integer", "description": "Epic ID", "required": True}
                },
                "returns": "Updated epic dictionary"
            },
            "delete_epic": {
                "name": "delete_epic",
                "description": "Deletes an epic by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "epic_id": {"type": "integer", "description": "Epic ID", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            },
            "assign_epic_to_user": {
                "name": "assign_epic_to_user",
                "description": "Assigns a specific epic to a specific user.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "epic_id": {"type": "integer", "description": "Epic ID", "required": True},
                    "user_id": {"type": "integer", "description": "User ID to assign to", "required": True}
                },
                "returns": "Updated epic dictionary"
            },
            "unassign_epic_from_user": {
                "name": "unassign_epic_from_user",
                "description": "Unassigns a specific epic (sets assigned user to null).",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "epic_id": {"type": "integer", "description": "Epic ID", "required": True}
                },
                "returns": "Updated epic dictionary"
            }
        },
        
        # ============================================
        # MILESTONE (SPRINT) TOOLS
        # ============================================
        "milestones": {
            "list_milestones": {
                "name": "list_milestones",
                "description": "Lists milestones (sprints) within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of milestone dictionaries"
            },
            "create_milestone": {
                "name": "create_milestone",
                "description": "Creates a new milestone (sprint) within a project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "name": {"type": "string", "description": "Milestone name", "required": True},
                    "estimated_start": {"type": "string", "description": "Start date (YYYY-MM-DD)", "required": True},
                    "estimated_finish": {"type": "string", "description": "End date (YYYY-MM-DD)", "required": True}
                },
                "returns": "Created milestone dictionary"
            },
            "get_milestone": {
                "name": "get_milestone",
                "description": "Gets detailed information about a specific milestone by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "milestone_id": {"type": "integer", "description": "Milestone ID", "required": True}
                },
                "returns": "Milestone details dictionary"
            },
            "update_milestone": {
                "name": "update_milestone",
                "description": "Updates details of an existing milestone.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "milestone_id": {"type": "integer", "description": "Milestone ID", "required": True}
                },
                "returns": "Updated milestone dictionary"
            },
            "delete_milestone": {
                "name": "delete_milestone",
                "description": "Deletes a milestone by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "milestone_id": {"type": "integer", "description": "Milestone ID", "required": True}
                },
                "returns": "Status dictionary confirming deletion"
            }
        },
        
        # ============================================
        # MEMBER/USER TOOLS
        # ============================================
        "members": {
            "get_project_members": {
                "name": "get_project_members",
                "description": "Lists members of a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of member dictionaries"
            },
            "invite_project_user": {
                "name": "invite_project_user",
                "description": "Invites a user to a project by email with a specific role.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True},
                    "email": {"type": "string", "description": "Email address to invite", "required": True},
                    "role_id": {"type": "integer", "description": "Role ID for the invited user", "required": True}
                },
                "returns": "Invitation result dictionary"
            }
        },
        
        # ============================================
        # WIKI TOOLS
        # ============================================
        "wiki": {
            "list_wiki_pages": {
                "name": "list_wiki_pages",
                "description": "Lists wiki pages within a specific project.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "project_id": {"type": "integer", "description": "Project ID", "required": True}
                },
                "returns": "List of wiki page dictionaries"
            },
            "get_wiki_page": {
                "name": "get_wiki_page",
                "description": "Gets a specific wiki page by its ID.",
                "parameters": {
                    "session_id": {"type": "string", "description": "Session ID", "required": True},
                    "wiki_page_id": {"type": "integer", "description": "Wiki page ID", "required": True}
                },
                "returns": "Wiki page details dictionary"
            }
        }
    }
    
    return TOOL_CATALOG


def build_tool_lookup(domain_tools: Dict[str, Callable]) -> Dict[str, Callable]:
    """
    Build a flat tool name -> function lookup from domain tools.
    
    Args:
        domain_tools: Dictionary of tool_name -> function mappings
        
    Returns:
        Same dictionary (already flat), ready for use in sandbox
    """
    return domain_tools


def get_tool_count() -> int:
    """Return total number of tools in catalog."""
    catalog = get_tool_catalog()
    return sum(len(tools) for tools in catalog.values())


def get_categories() -> list:
    """Return list of all tool categories."""
    return list(get_tool_catalog().keys())


# Catalog statistics
if __name__ == "__main__":
    catalog = get_tool_catalog()
    print(f"Total categories: {len(catalog)}")
    print(f"Total tools: {get_tool_count()}")
    print("\nTools by category:")
    for category, tools in catalog.items():
        print(f"  {category}: {len(tools)} tools")

