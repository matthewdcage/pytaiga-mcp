# server_fastmcp.py
"""
Taiga MCP Server with Resilience Features.
Implements lazy authentication, automatic session recovery, and retry logic.
"""
import logging
import logging.config
import uuid
import os
from typing import Optional, List, Dict, Any
from datetime import datetime

from mcp.server.fastmcp import FastMCP
from pytaigaclient.exceptions import TaigaException
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    RetryError
)

# Local imports
from src.taiga_client import TaigaClientWrapper
from src.resilience import (
    config as resilience_config,
    session_state,
    TaigaError,
    TaigaErrorCode,
    classify_exception,
    transient_error,
    session_expired_error,
    auth_failed_error,
    ConnectionStatus,
    HealthCheckResult,
)

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()  # Log to stderr by default
    ]
)
logger = logging.getLogger(__name__)
# Quiet down pytaigaclient library logging if needed
logging.getLogger("pytaigaclient").setLevel(logging.WARNING)

# --- Manual Session Management ---
# Store active sessions: session_id -> TaigaClientWrapper instance
active_sessions: Dict[str, TaigaClientWrapper] = {}

# --- Auto-login Support ---
# Global session ID for auto-authenticated session
_auto_session_id: Optional[str] = None
_auto_login_attempted: bool = False  # Track if we've tried auto-login


# --- MCP Server Definition ---
mcp = FastMCP(
    "Taiga Bridge (Session ID)",
    dependencies=["pytaigaclient", "tenacity"]
)


# --- Resilient Auto-login Function ---
def _get_auto_login_credentials() -> tuple:
    """
    Get auto-login credentials from environment variables.
    
    Returns:
        Tuple of (host, username, password) or (None, None, None) if not configured
    """
    taiga_host = os.getenv("TAIGA_API_URL") or os.getenv("TAIGA_HOST")
    taiga_username = os.getenv("TAIGA_USERNAME")
    taiga_password = os.getenv("TAIGA_PASSWORD")
    
    if not all([taiga_host, taiga_username, taiga_password]):
        return None, None, None
    
    return taiga_host, taiga_username, taiga_password


def _auto_login_with_retry() -> Optional[str]:
    """
    Attempts to auto-login using environment variables with retry logic.
    Returns session_id if successful, None otherwise.
    
    Uses exponential backoff for transient failures.
    """
    global _auto_session_id, _auto_login_attempted
    _auto_login_attempted = True
    
    # Check if already auto-logged in and session is valid
    if _auto_session_id and _auto_session_id in active_sessions:
        client = active_sessions[_auto_session_id]
        if client.is_authenticated:
            # Validate the session is still working
            if client.validate_session():
                logger.debug(f"Existing auto-session still valid: {_auto_session_id[:8]}...")
                return _auto_session_id
            else:
                logger.warning("Existing auto-session expired, will re-authenticate")
                # Clear the old session
                active_sessions.pop(_auto_session_id, None)
                _auto_session_id = None
    
    # Get credentials
    taiga_host, taiga_username, taiga_password = _get_auto_login_credentials()
    
    if not all([taiga_host, taiga_username, taiga_password]):
        logger.info("Auto-login not configured (missing TAIGA_API_URL, TAIGA_USERNAME, or TAIGA_PASSWORD)")
        return None
    
    # Attempt login with retry
    max_retries = resilience_config.max_retries
    retry_delay = resilience_config.retry_delay
    
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Auto-login attempt {attempt}/{max_retries} for user '{taiga_username}' on {taiga_host}")
            wrapper = TaigaClientWrapper(host=taiga_host)
            login_successful = wrapper.login(username=taiga_username, password=taiga_password)
            
            if login_successful:
                _auto_session_id = str(uuid.uuid4())
                active_sessions[_auto_session_id] = wrapper
                session_state.record_auth(_auto_session_id)
                logger.info(f"Auto-login successful! Session ID: {_auto_session_id[:8]}...")
                return _auto_session_id
            else:
                logger.error("Auto-login failed: login returned False")
                last_error = "Login returned False"
                
        except TaigaException as e:
            last_error = e
            error_msg = str(e).lower()
            # Don't retry on credential errors
            if "401" in error_msg or "unauthorized" in error_msg or "password" in error_msg:
                logger.error(f"Auto-login failed with credential error: {e}")
                break
            logger.warning(f"Auto-login attempt {attempt} failed: {e}")
            
        except (ConnectionError, TimeoutError, OSError) as e:
            last_error = e
            logger.warning(f"Auto-login attempt {attempt} failed with network error: {e}")
            
        except Exception as e:
            last_error = e
            logger.error(f"Auto-login attempt {attempt} failed with unexpected error: {e}")
        
        # Wait before retry (except on last attempt)
        if attempt < max_retries:
            wait_time = retry_delay * (2 ** (attempt - 1))  # Exponential backoff
            wait_time = min(wait_time, 30)  # Cap at 30 seconds
            logger.info(f"Waiting {wait_time:.1f}s before retry...")
            import time
            time.sleep(wait_time)
    
    logger.error(f"Auto-login failed after {max_retries} attempts. Last error: {last_error}")
    return None


def _ensure_valid_session() -> str:
    """
    Ensures a valid session exists, attempting authentication if needed.
    
    This is the core resilience function that:
    1. Checks if we have a valid auto-session
    2. Validates the session is still working
    3. Attempts re-authentication if session expired
    4. Uses retry logic for transient failures
    
    Returns:
        A valid session_id
        
    Raises:
        PermissionError: If no valid session can be established
    """
    global _auto_session_id
    
    # Check if we have a potentially valid session
    if _auto_session_id and _auto_session_id in active_sessions:
        client = active_sessions[_auto_session_id]
        
        # Check if session is fresh (not expired based on time)
        if session_state.is_session_fresh(resilience_config.session_refresh_interval):
            if client.is_authenticated:
                logger.debug(f"Using fresh auto-session: {_auto_session_id[:8]}...")
                return _auto_session_id
        else:
            # Session might be stale, validate it
            logger.debug("Session age exceeded refresh interval, validating...")
            if client.validate_session():
                # Still valid, update the auth time
                session_state.record_auth(_auto_session_id)
                logger.debug(f"Session validated successfully: {_auto_session_id[:8]}...")
                return _auto_session_id
            else:
                logger.info("Session expired, will re-authenticate")
    
    # Need to (re)authenticate
    session_id = _auto_login_with_retry()
    
    if session_id:
        return session_id
    
    # Check if credentials are configured
    taiga_host, taiga_username, _ = _get_auto_login_credentials()
    if not taiga_host or not taiga_username:
        raise PermissionError(
            "No session available and auto-login not configured. "
            "Either call login() to get a session_id, or configure TAIGA_API_URL, "
            "TAIGA_USERNAME, and TAIGA_PASSWORD environment variables for auto-login."
        )
    
    raise PermissionError(
        f"Failed to establish session after {resilience_config.max_retries} attempts. "
        "Please check Taiga server availability and credentials."
    )


# NOTE: We do NOT call _auto_login() at module load anymore (lazy initialization)
# The first tool call will trigger authentication via _ensure_valid_session()
logger.info("Taiga MCP Server initialized with lazy authentication (will authenticate on first tool call)")


# --- Helper Function for Session Validation ---


def _get_authenticated_client(session_id: Optional[str] = None) -> TaigaClientWrapper:
    """
    Retrieves the authenticated TaigaClientWrapper for a given session ID.
    If session_id is None or empty, uses lazy auto-login with retry.
    
    This function now implements resilient session handling:
    - Lazy authentication (on first use)
    - Automatic session validation
    - Automatic re-authentication on expiry
    - Retry logic for transient failures
    
    Args:
        session_id: Optional session ID. If not provided, uses auto-session.
        
    Returns:
        Authenticated TaigaClientWrapper
        
    Raises:
        PermissionError: If session is invalid and cannot be recovered
    """
    # If no session_id provided, use auto-session with lazy init
    if not session_id or session_id.strip() == "":
        # This will authenticate if needed, with retry logic
        auto_session = _ensure_valid_session()
        session_id = auto_session
    
    client = active_sessions.get(session_id)
    
    # Check if the client exists
    if not client:
        logger.warning(f"Session ID not found: {session_id[:8] if session_id else 'None'}...")
        raise PermissionError(
            f"Invalid session ID: '{session_id}'. Please login again or use auto-login."
        )
    
    # Check if the client is authenticated
    if not client.is_authenticated:
        logger.warning(f"Session not authenticated: {session_id[:8]}...")
        
        # Try to re-authenticate if we have stored credentials
        if client.has_stored_credentials:
            try:
                logger.info(f"Attempting to re-authenticate session {session_id[:8]}...")
                if client.relogin():
                    session_state.record_auth(session_id)
                    logger.info(f"Re-authentication successful for session {session_id[:8]}...")
                    return client
            except Exception as e:
                logger.error(f"Re-authentication failed: {e}")
        
        raise PermissionError(
            f"Session expired: '{session_id}'. Please login again."
        )
    
    logger.debug(f"Retrieved valid client for session ID: {session_id[:8]}...")
    return client

# --- MCP Tools ---


@mcp.tool("login", description="Logs into a Taiga instance using username/password and returns a session_id for subsequent authenticated calls.")
def login(host: str, username: str, password: str) -> Dict[str, str]:
    """
    Handles Taiga login and creates a session.

    Args:
        host: The URL of the Taiga instance (e.g., 'https://tree.taiga.io').
        username: The Taiga username.
        password: The Taiga password.

    Returns:
        A dictionary containing the session_id upon successful login.
        Example: {"session_id": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"}
    """
    logger.info(f"Executing login tool for user '{username}' on host '{host}'")

    try:
        wrapper = TaigaClientWrapper(host=host)
        login_successful = wrapper.login(username=username, password=password)

        if login_successful:
            # Generate a unique session ID
            new_session_id = str(uuid.uuid4())
            # Store the authenticated wrapper in our manual session store
            active_sessions[new_session_id] = wrapper
            logger.info(
                f"Login successful for '{username}'. Created session ID: {new_session_id}")
            # Return the session ID to the client
            return {"session_id": new_session_id}
        else:
            # Should not happen if login raises exception on failure, but handle defensively
            logger.error(
                f"Login attempt for '{username}' returned False unexpectedly.")
            raise RuntimeError("Login failed for an unknown reason.")

    except (ValueError, TaigaException) as e:
        logger.error(f"Login failed for '{username}': {e}", exc_info=False)
        # Re-raise the exception - FastMCP will turn it into an error response
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error during login for '{username}': {e}", exc_info=True)
        raise RuntimeError(
            f"An unexpected server error occurred during login: {e}")

# server_fastmcp.py

# ... (keep existing imports, logging setup, active_sessions, FastMCP instance) ...
# ... (keep _get_authenticated_client helper function) ...
# ... (keep login tool function) ...


# --- Project Tools ---

@mcp.tool("list_projects", description="Lists projects accessible to the user. Optional session_id (uses auto-login if not provided).")
def list_projects(session_id: str = "") -> List[Dict[str, Any]]:
    """Lists projects accessible by the authenticated user."""
    logger.info(f"Executing list_projects for session {session_id[:8] if session_id else 'auto'}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.method()
        projects = taiga_client_wrapper.api.projects.list()
        # Remove .to_dict() as pytaigaclient should return dicts
        # result = [p.to_dict() for p in projects]
        logger.info(
            f"list_projects successful for session {session_id[:8]}, found {len(projects)} projects.")
        return projects # Return directly
    except TaigaException as e:
        logger.error(f"Taiga API error listing projects: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(f"Unexpected error listing projects: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing projects: {e}")


@mcp.tool("list_all_projects", description="Lists all projects visible to the user (requires admin privileges for full list). Uses the provided session_id.")
def list_all_projects(session_id: str) -> List[Dict[str, Any]]:
    """Lists all projects visible to the authenticated user (scope depends on permissions)."""
    logger.info(f"Executing list_all_projects for session {session_id[:8]}...")
    # pytaigaclient's list() likely behaves similarly to python-taiga's
    return list_projects(session_id) # Keep delegation


@mcp.tool("get_project", description="Gets detailed information about a specific project by its ID.")
def get_project(session_id: str, project_id: int) -> Dict[str, Any]:
    """Retrieves project details by ID."""
    logger.info(
        f"Executing get_project ID {project_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.get(project_id)
        project = taiga_client_wrapper.api.projects.get(project_id)
        # return project.to_dict() # Remove .to_dict()
        return project # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting project: {e}")


@mcp.tool("get_project_by_slug", description="Gets detailed information about a specific project by its slug.")
def get_project_by_slug(session_id: str, slug: str) -> Dict[str, Any]:
    """Retrieves project details by slug."""
    logger.info(
        f"Executing get_project_by_slug '{slug}' for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.get(slug=...)
        project = taiga_client_wrapper.api.projects.get(slug=slug)
        # return project.to_dict() # Remove .to_dict()
        return project # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting project by slug '{slug}': {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting project by slug '{slug}': {e}", exc_info=True)
        raise RuntimeError(f"Server error getting project by slug: {e}")


@mcp.tool("create_project", description="Creates a new project.")
def create_project(session_id: str, name: str, description: str, **kwargs) -> Dict[str, Any]:
    """Creates a new project. Requires name and description. Optional args (e.g., is_private) via kwargs."""
    logger.info(
        f"Executing create_project '{name}' for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id)
    if not name or not description:
        raise ValueError("Project name and description are required.")
    try:
        # Use pytaigaclient syntax: client.projects.create(name=..., description=..., **kwargs)
        new_project = taiga_client_wrapper.api.projects.create(
            name=name, description=description, **kwargs
        )
        logger.info(f"Project '{name}' created successfully (ID: {new_project.get('id', 'N/A')}).")
        return new_project # Return the created project dict
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating project '{name}': {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error creating project '{name}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating project: {e}")


@mcp.tool("update_project", description="Updates details of an existing project.")
def update_project(session_id: str, project_id: int, **kwargs) -> Dict[str, Any]:
    """Updates a project. Pass fields to update as keyword arguments (e.g., name='New Name', description='New Desc')."""
    logger.info(
        f"Executing update_project ID {project_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient update pattern: client.resource.update(id=..., data=...)
        if not kwargs:
             logger.info(f"No fields provided for update on project {project_id}")
             # Return current state if no updates provided
             return taiga_client_wrapper.api.projects.get(project_id=project_id)

        # First fetch the project to get its current version
        current_project = taiga_client_wrapper.api.projects.get(project_id=project_id)
        version = current_project.get('version')
        if not version:
            raise ValueError(f"Could not determine version for project {project_id}")
            
        # The project update method requires project_id, version, and project_data
        updated_project = taiga_client_wrapper.api.projects.update(
            project_id=project_id, 
            version=version, 
            project_data=kwargs
        )
        logger.info(f"Project {project_id} update request sent.")
        # Return the result from the update call
        return updated_project
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating project: {e}")


@mcp.tool("delete_project", description="Deletes a project by its ID. This is irreversible.")
def delete_project(session_id: str, project_id: int) -> Dict[str, Any]:
    """Deletes a project by ID."""
    logger.warning(
        f"Executing delete_project ID {project_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.delete(id=...)
        taiga_client_wrapper.api.projects.delete(project_id)
        logger.info(f"Project {project_id} deleted successfully.")
        return {"status": "deleted", "project_id": project_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting project: {e}")


# @mcp.tool("get_project_roles", description="Lists the available roles within a specific project.")
# def get_project_roles(session_id: str, project_id: int) -> List[Dict[str, Any]]:
#     """Retrieves the list of roles for a project. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_project_roles called, but not supported by pytaigaclient. Project: {project_id}")
#     raise NotImplementedError("Listing project-specific roles is not currently supported by the pytaigaclient wrapper.")

# --- User Story Tools ---

@mcp.tool("list_user_stories", description="Lists user stories within a specific project, optionally filtered.")
def list_user_stories(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    """Lists user stories for a project. Optional filters like 'milestone', 'status', 'assigned_to' can be passed as keyword arguments."""
    logger.info(
        f"Executing list_user_stories for project {project_id}, session {session_id[:8]}, filters: {filters}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project=..., **filters)
        stories = taiga_client_wrapper.api.user_stories.list(project=project_id, **filters)
        # return [s.to_dict() for s in stories] # Remove .to_dict()
        return stories # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing user stories for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing user stories for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing user stories: {e}")


@mcp.tool("create_user_story", description="Creates a new user story within a project. Optional session_id (uses auto-login if not provided).")
def create_user_story(project_id: int, subject: str, session_id: str = "", **kwargs) -> Dict[str, Any]:
    """Creates a user story. Requires project_id and subject. Optional fields (description, milestone_id, status_id, assigned_to_id, etc.) via kwargs."""
    logger.info(
        f"Executing create_user_story '{subject}' in project {project_id}, session {session_id[:8] if session_id else 'auto'}...")
    
    # Validate required parameters
    if not subject or not subject.strip():
        raise ValueError("User story subject cannot be empty or whitespace only.")
    if not isinstance(project_id, int) or project_id <= 0:
        raise ValueError(f"Invalid project_id: {project_id}. Must be a positive integer.")
    
    taiga_client_wrapper = _get_authenticated_client(session_id)
    
    try:
        # Use pytaigaclient syntax: client.resource.create(project=..., subject=..., **kwargs)
        story = taiga_client_wrapper.api.user_stories.create(
            project=project_id, subject=subject.strip(), **kwargs)
        logger.info(
            f"User story '{subject}' created successfully (ID: {story.get('id', 'N/A')}).")
        return story
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating user story '{subject}': {e}", exc_info=False)
        raise TaigaException(f"Failed to create user story in project {project_id}: {str(e)}")
    except Exception as e:
        logger.error(
            f"Unexpected error creating user story '{subject}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating user story: {e}")


@mcp.tool("get_user_story", description="Gets detailed information about a specific user story by its ID.")
def get_user_story(session_id: str, user_story_id: int) -> Dict[str, Any]:
    """Retrieves user story details by ID."""
    logger.info(
        f"Executing get_user_story ID {user_story_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # User stories expects user_story_id as a positional argument
        story = taiga_client_wrapper.api.user_stories.get(user_story_id)
        # return story.to_dict() # Remove .to_dict()
        return story # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting user story {user_story_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting user story {user_story_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting user story: {e}")


# @mcp.tool("get_user_story_by_ref", description="Gets detailed information about a specific user story by its reference number within a project.")
# def get_user_story_by_ref(session_id: str, project_id: int, ref: int) -> Dict[str, Any]:
#     """Retrieves user story details by project ID and reference number. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_user_story_by_ref called, but not supported by pytaigaclient. Project: {project_id}, Ref: {ref}")
#     raise NotImplementedError("Getting user stories by reference number is not currently supported by the pytaigaclient wrapper.")


@mcp.tool("update_user_story", description="Updates details of an existing user story.")
def update_user_story(session_id: str, user_story_id: int, **kwargs) -> Dict[str, Any]:
    """Updates a user story. Pass fields to update as keyword arguments (e.g., subject, description, status_id, assigned_to)."""
    logger.info(
        f"Executing update_user_story ID {user_story_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient update pattern: client.resource.edit for partial updates
        if not kwargs:
             logger.info(f"No fields provided for update on user story {user_story_id}")
             return taiga_client_wrapper.api.user_stories.get(user_story_id)

        # Get current user story data to retrieve version
        current_story = taiga_client_wrapper.api.user_stories.get(user_story_id)
        version = current_story.get('version')
        if not version:
            raise ValueError(f"Could not determine version for user story {user_story_id}")
            
        # Use edit method for partial updates with keyword arguments
        updated_story = taiga_client_wrapper.api.user_stories.edit(
            user_story_id=user_story_id,
            version=version,
            **kwargs
        )
        logger.info(f"User story {user_story_id} update request sent.")
        return updated_story
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating user story {user_story_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating user story {user_story_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating user story: {e}")


@mcp.tool("delete_user_story", description="Deletes a user story by its ID.")
def delete_user_story(session_id: str, user_story_id: int) -> Dict[str, Any]:
    """Deletes a user story by ID."""
    logger.warning(
        f"Executing delete_user_story ID {user_story_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.delete(id=...)
        taiga_client_wrapper.api.user_stories.delete(id=user_story_id)
        logger.info(f"User story {user_story_id} deleted successfully.")
        return {"status": "deleted", "user_story_id": user_story_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting user story {user_story_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting user story {user_story_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting user story: {e}")


@mcp.tool("assign_user_story_to_user", description="Assigns a specific user story to a specific user.")
def assign_user_story_to_user(session_id: str, user_story_id: int, user_id: int) -> Dict[str, Any]:
    """Assigns a user story to a user."""
    logger.info(
        f"Executing assign_user_story_to_user: US {user_story_id} -> User {user_id}, session {session_id[:8]}...")
    # Delegate to update_user_story, assuming 'assigned_to' key works
    return update_user_story(session_id, user_story_id, assigned_to=user_id)


@mcp.tool("unassign_user_story_from_user", description="Unassigns a specific user story (sets assigned user to null).")
def unassign_user_story_from_user(session_id: str, user_story_id: int) -> Dict[str, Any]:
    """Unassigns a user story."""
    logger.info(
        f"Executing unassign_user_story_from_user: US {user_story_id}, session {session_id[:8]}...")
    # Delegate to update_user_story with assigned_to=None
    return update_user_story(session_id, user_story_id, assigned_to=None)


@mcp.tool("get_user_story_statuses", description="Lists the available statuses for user stories within a specific project.")
def get_user_story_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of user story statuses for a project."""
    logger.info(
        f"Executing get_user_story_statuses for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        # Update resource name: user_story_statuses -> userstory_statuses
        statuses = taiga_client_wrapper.api.userstory_statuses.list(project_id=project_id)
        # return [s.to_dict() for s in statuses] # Remove .to_dict()
        return statuses # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting user story statuses for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting user story statuses for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting user story statuses: {e}")


# --- Task Tools ---

@mcp.tool("list_tasks", description="Lists tasks within a specific project, optionally filtered.")
def list_tasks(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    """Lists tasks for a project. Optional filters like 'milestone', 'status', 'user_story', 'assigned_to' can be passed as keyword arguments."""
    logger.info(
        f"Executing list_tasks for project {project_id}, session {session_id[:8]}, filters: {filters}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # pytaigaclient Tasks.list expects query_params as a dict
        # Format: list(query_params=Optional[Dict[str, Any]])
        query_params = {"project": project_id, **filters}
        tasks = taiga_client_wrapper.api.tasks.list(query_params=query_params)
        return tasks # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing tasks for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing tasks for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing tasks: {e}")


@mcp.tool("create_task", description="Creates a new task within a project. Optional session_id (uses auto-login if not provided).")
def create_task(project_id: int, subject: str, session_id: str = "", **kwargs) -> Dict[str, Any]:
    """Creates a task. Requires project_id and subject. Optional fields (description, milestone_id, status_id, user_story_id, assigned_to_id, etc.) via kwargs."""
    logger.info(
        f"Executing create_task '{subject}' in project {project_id}, session {session_id[:8] if session_id else 'auto'}...")
    
    # Validate required parameters
    if not subject or not subject.strip():
        raise ValueError("Task subject cannot be empty or whitespace only.")
    if not isinstance(project_id, int) or project_id <= 0:
        raise ValueError(f"Invalid project_id: {project_id}. Must be a positive integer.")
    
    taiga_client_wrapper = _get_authenticated_client(session_id)
    
    try:
        # pytaigaclient Tasks.create expects a 'data' dict, not **kwargs
        # Format: create(project=int, subject=str, data=Optional[Dict])
        task = taiga_client_wrapper.api.tasks.create(
            project=project_id, 
            subject=subject.strip(), 
            data=kwargs if kwargs else None
        )
        logger.info(f"Task '{subject}' created successfully (ID: {task.get('id', 'N/A')}).")
        return task
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating task '{subject}': {e}", exc_info=False)
        # Re-raise with more context
        raise TaigaException(f"Failed to create task in project {project_id}: {str(e)}")
    except Exception as e:
        logger.error(
            f"Unexpected error creating task '{subject}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating task: {e}")


@mcp.tool("get_task", description="Gets detailed information about a specific task by its ID.")
def get_task(session_id: str, task_id: int) -> Dict[str, Any]:
    """Retrieves task details by ID."""
    logger.info(
        f"Executing get_task ID {task_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Tasks expects task_id as a positional argument 
        task = taiga_client_wrapper.api.tasks.get(task_id)
        # return task.to_dict() # Remove .to_dict()
        return task # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting task {task_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting task {task_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting task: {e}")


# @mcp.tool("get_task_by_ref", description="Gets detailed information about a specific task by its reference number within a project.")
# def get_task_by_ref(session_id: str, project_id: int, ref: int) -> Dict[str, Any]:
#     """Retrieves task details by project ID and reference number. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_task_by_ref called, but not supported by pytaigaclient. Project: {project_id}, Ref: {ref}")
#     raise NotImplementedError("Getting tasks by reference number is not currently supported by the pytaigaclient wrapper.")


@mcp.tool("update_task", description="Updates details of an existing task.")
def update_task(session_id: str, task_id: int, **kwargs) -> Dict[str, Any]:
    """Updates a task. Pass fields to update as keyword arguments (e.g., subject, description, status_id, assigned_to)."""
    logger.info(
        f"Executing update_task ID {task_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient edit pattern for partial updates
        if not kwargs:
             logger.info(f"No fields provided for update on task {task_id}")
             return taiga_client_wrapper.api.tasks.get(task_id)

        # Get current task data to retrieve version
        current_task = taiga_client_wrapper.api.tasks.get(task_id)
        version = current_task.get('version')
        if not version:
            raise ValueError(f"Could not determine version for task {task_id}")
            
        # pytaigaclient Tasks.edit expects: edit(task_id, version, data)
        # Format: edit(task_id=int, version=int, data=Dict[str, Any])
        updated_task = taiga_client_wrapper.api.tasks.edit(
            task_id=task_id,
            version=version,
            data=kwargs
        )
        logger.info(f"Task {task_id} update request sent.")
        return updated_task
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating task {task_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating task {task_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating task: {e}")


@mcp.tool("delete_task", description="Deletes a task by its ID.")
def delete_task(session_id: str, task_id: int) -> Dict[str, Any]:
    """Deletes a task by ID."""
    logger.warning(
        f"Executing delete_task ID {task_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # pytaigaclient Tasks.delete expects task_id as positional argument
        # Format: delete(task_id)
        taiga_client_wrapper.api.tasks.delete(task_id)
        logger.info(f"Task {task_id} deleted successfully.")
        return {"status": "deleted", "task_id": task_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting task {task_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting task {task_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting task: {e}")


@mcp.tool("assign_task_to_user", description="Assigns a specific task to a specific user.")
def assign_task_to_user(session_id: str, task_id: int, user_id: int) -> Dict[str, Any]:
    """Assigns a task to a user."""
    logger.info(
        f"Executing assign_task_to_user: Task {task_id} -> User {user_id}, session {session_id[:8]}...")
    # Delegate to update_task
    return update_task(session_id, task_id, assigned_to=user_id)


@mcp.tool("unassign_task_from_user", description="Unassigns a specific task (sets assigned user to null).")
def unassign_task_from_user(session_id: str, task_id: int) -> Dict[str, Any]:
    """Unassigns a task."""
    logger.info(
        f"Executing unassign_task_from_user: Task {task_id}, session {session_id[:8]}...")
    # Delegate to update_task
    return update_task(session_id, task_id, assigned_to=None)


# @mcp.tool("get_task_statuses", description="Lists the available statuses for tasks within a specific project.")
# def get_task_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
#     """Retrieves the list of task statuses for a project. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_task_statuses called, but not supported by pytaigaclient. Project: {project_id}")
#     raise NotImplementedError("Listing task statuses is not currently supported by the pytaigaclient wrapper.")

# --- Issue Tools ---

@mcp.tool("list_issues", description="Lists issues within a specific project, optionally filtered.")
def list_issues(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    """Lists issues for a project. Optional filters like 'milestone', 'status', 'priority', 'severity', 'type', 'assigned_to' can be passed as kwargs."""
    logger.info(
        f"Executing list_issues for project {project_id}, session {session_id[:8]}, filters: {filters}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # pytaigaclient Issues.list expects query_params as a dict
        # Format: list(query_params=Optional[Dict[str, Any]])
        query_params = {"project": project_id, **filters}
        issues = taiga_client_wrapper.api.issues.list(query_params=query_params)
        return issues # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing issues for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing issues for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing issues: {e}")


@mcp.tool("create_issue", description="Creates a new issue within a project.")
def create_issue(session_id: str, project_id: int, subject: str, priority_id: int, status_id: int, severity_id: int, type_id: int, **kwargs) -> Dict[str, Any]:
    """Creates an issue. Requires project_id, subject, priority_id, status_id, severity_id, type_id. Optional fields (description, assigned_to_id, etc.) via kwargs."""
    logger.info(
        f"Executing create_issue '{subject}' in project {project_id}, session {session_id[:8]}...")
    
    # Validate required parameters
    if not subject or not subject.strip():
        raise ValueError("Issue subject cannot be empty or whitespace only.")
    if not isinstance(project_id, int) or project_id <= 0:
        raise ValueError(f"Invalid project_id: {project_id}. Must be a positive integer.")
    
    # Validate required IDs
    for param_name, param_value in [
        ("priority_id", priority_id),
        ("status_id", status_id),
        ("severity_id", severity_id),
        ("type_id", type_id)
    ]:
        if not isinstance(param_value, int) or param_value <= 0:
            raise ValueError(f"Invalid {param_name}: {param_value}. Must be a positive integer. Use get_issue_priorities/statuses/severities/types to get valid IDs.")
    
    taiga_client_wrapper = _get_authenticated_client(session_id)
    
    try:
        # pytaigaclient Issues.create expects a 'data' dict, not **kwargs
        # Format: create(project=int, subject=str, data=Optional[Dict])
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
        logger.info(
            f"Issue '{subject}' created successfully (ID: {issue.get('id', 'N/A')}).")
        return issue
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating issue '{subject}': {e}", exc_info=False)
        raise TaigaException(f"Failed to create issue in project {project_id}: {str(e)}")
    except Exception as e:
        logger.error(
            f"Unexpected error creating issue '{subject}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating issue: {e}")


@mcp.tool("get_issue", description="Gets detailed information about a specific issue by its ID.")
def get_issue(session_id: str, issue_id: int) -> Dict[str, Any]:
    """Retrieves issue details by ID."""
    logger.info(
        f"Executing get_issue ID {issue_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Issues expects issue_id as a positional argument
        issue = taiga_client_wrapper.api.issues.get(issue_id)
        # return issue.to_dict() # Remove .to_dict()
        return issue # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting issue {issue_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting issue {issue_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting issue: {e}")


# @mcp.tool("get_issue_by_ref", description="Gets detailed information about a specific issue by its reference number within a project.")
# def get_issue_by_ref(session_id: str, project_id: int, ref: int) -> Dict[str, Any]:
#     """Retrieves issue details by project ID and reference number. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_issue_by_ref called, but not supported by pytaigaclient. Project: {project_id}, Ref: {ref}")
#     raise NotImplementedError("Getting issues by reference number is not currently supported by the pytaigaclient wrapper.")


@mcp.tool("update_issue", description="Updates details of an existing issue.")
def update_issue(session_id: str, issue_id: int, **kwargs) -> Dict[str, Any]:
    """Updates an issue. Pass fields to update as keyword arguments (e.g., subject, description, status_id, assigned_to)."""
    logger.info(
        f"Executing update_issue ID {issue_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient edit pattern for partial updates
        if not kwargs:
             logger.info(f"No fields provided for update on issue {issue_id}")
             return taiga_client_wrapper.api.issues.get(issue_id)

        # Get current issue data to retrieve version
        current_issue = taiga_client_wrapper.api.issues.get(issue_id)
        version = current_issue.get('version')
        if not version:
            raise ValueError(f"Could not determine version for issue {issue_id}")
            
        # pytaigaclient Issues.edit expects: edit(issue_id, version, data)
        # Format: edit(issue_id=int, version=int, data=Dict[str, Any])
        updated_issue = taiga_client_wrapper.api.issues.edit(
            issue_id=issue_id,
            version=version,
            data=kwargs
        )
        logger.info(f"Issue {issue_id} update request sent.")
        return updated_issue
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating issue {issue_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating issue {issue_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating issue: {e}")


@mcp.tool("delete_issue", description="Deletes an issue by its ID.")
def delete_issue(session_id: str, issue_id: int) -> Dict[str, Any]:
    """Deletes an issue by ID."""
    logger.warning(
        f"Executing delete_issue ID {issue_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.delete(id=...)
        taiga_client_wrapper.api.issues.delete(id=issue_id)
        logger.info(f"Issue {issue_id} deleted successfully.")
        return {"status": "deleted", "issue_id": issue_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting issue {issue_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting issue {issue_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting issue: {e}")


@mcp.tool("assign_issue_to_user", description="Assigns a specific issue to a specific user.")
def assign_issue_to_user(session_id: str, issue_id: int, user_id: int) -> Dict[str, Any]:
    """Assigns an issue to a user."""
    logger.info(
        f"Executing assign_issue_to_user: Issue {issue_id} -> User {user_id}, session {session_id[:8]}...")
    # Delegate to update_issue
    return update_issue(session_id, issue_id, assigned_to=user_id)


@mcp.tool("unassign_issue_from_user", description="Unassigns a specific issue (sets assigned user to null).")
def unassign_issue_from_user(session_id: str, issue_id: int) -> Dict[str, Any]:
    """Unassigns an issue."""
    logger.info(
        f"Executing unassign_issue_from_user: Issue {issue_id}, session {session_id[:8]}...")
    # Delegate to update_issue
    return update_issue(session_id, issue_id, assigned_to=None)


@mcp.tool("get_issue_statuses", description="Lists the available statuses for issues within a specific project.")
def get_issue_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of issue statuses for a project."""
    logger.info(
        f"Executing get_issue_statuses for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        statuses = taiga_client_wrapper.api.issue_statuses.list(project_id=project_id)
        # return [s.to_dict() for s in statuses] # Remove .to_dict()
        return statuses # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting issue statuses for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting issue statuses for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting issue statuses: {e}")


@mcp.tool("get_issue_priorities", description="Lists the available priorities for issues within a specific project.")
def get_issue_priorities(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of issue priorities for a project."""
    logger.info(
        f"Executing get_issue_priorities for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        # Update resource name: priorities -> issue_priorities
        priorities = taiga_client_wrapper.api.issue_priorities.list(project_id=project_id)
        # return [p.to_dict() for p in priorities] # Remove .to_dict()
        return priorities # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting issue priorities for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting issue priorities for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting issue priorities: {e}")


@mcp.tool("get_issue_severities", description="Lists the available severities for issues within a specific project.")
def get_issue_severities(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of issue severities for a project."""
    logger.info(
        f"Executing get_issue_severities for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        # Update resource name: severities -> issue_severities
        severities = taiga_client_wrapper.api.issue_severities.list(project_id=project_id)
        # return [s.to_dict() for s in severities] # Remove .to_dict()
        return severities # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting issue severities for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting issue severities for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting issue severities: {e}")


@mcp.tool("get_issue_types", description="Lists the available types for issues within a specific project.")
def get_issue_types(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of issue types for a project."""
    logger.info(
        f"Executing get_issue_types for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        types = taiga_client_wrapper.api.issue_types.list(project_id=project_id)
        # return [t.to_dict() for t in types] # Remove .to_dict()
        return types # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting issue types for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting issue types for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting issue types: {e}")


# --- Epic Tools ---

@mcp.tool("list_epics", description="Lists epics within a specific project, optionally filtered.")
def list_epics(session_id: str, project_id: int, **filters) -> List[Dict[str, Any]]:
    """Lists epics for a project. Optional filters like 'status', 'assigned_to' can be passed as keyword arguments."""
    logger.info(
        f"Executing list_epics for project {project_id}, session {session_id[:8]}, filters: {filters}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # pytaigaclient Epics.list expects query_params as a dict
        # Format: list(query_params=Optional[Dict[str, Any]])
        query_params = {"project": project_id, **filters}
        epics = taiga_client_wrapper.api.epics.list(query_params=query_params)
        return epics # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing epics for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing epics for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing epics: {e}")


@mcp.tool("create_epic", description="Creates a new epic within a project.")
def create_epic(session_id: str, project_id: int, subject: str, **kwargs) -> Dict[str, Any]:
    """Creates an epic. Requires project_id and subject. Optional fields (description, status_id, assigned_to_id, color, etc.) via kwargs."""
    logger.info(
        f"Executing create_epic '{subject}' in project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    if not subject:
        raise ValueError("Epic subject cannot be empty.")
    try:
        # Use pytaigaclient syntax: client.resource.create(project=..., subject=..., **kwargs)
        epic = taiga_client_wrapper.api.epics.create(project=project_id, subject=subject, **kwargs)
        logger.info(f"Epic '{subject}' created successfully (ID: {epic.get('id', 'N/A')}).")
        # return epic.to_dict() # Remove .to_dict()
        return epic # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating epic '{subject}': {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error creating epic '{subject}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating epic: {e}")


@mcp.tool("get_epic", description="Gets detailed information about a specific epic by its ID.")
def get_epic(session_id: str, epic_id: int) -> Dict[str, Any]:
    """Retrieves epic details by ID."""
    logger.info(
        f"Executing get_epic ID {epic_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Epics expects epic_id as a positional argument
        epic = taiga_client_wrapper.api.epics.get(epic_id)
        # return epic.to_dict() # Remove .to_dict()
        return epic # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting epic {epic_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting epic {epic_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting epic: {e}")


# @mcp.tool("get_epic_by_ref", description="Gets detailed information about a specific epic by its reference number within a project.")
# def get_epic_by_ref(session_id: str, project_id: int, ref: int) -> Dict[str, Any]:
#     """Retrieves epic details by project ID and reference number. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_epic_by_ref called, but not supported by pytaigaclient. Project: {project_id}, Ref: {ref}")
#     raise NotImplementedError("Getting epics by reference number is not currently supported by the pytaigaclient wrapper.")


@mcp.tool("update_epic", description="Updates details of an existing epic.")
def update_epic(session_id: str, epic_id: int, **kwargs) -> Dict[str, Any]:
    """Updates an epic. Pass fields to update as keyword arguments (e.g., subject, description, status_id, assigned_to, color)."""
    logger.info(
        f"Executing update_epic ID {epic_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient edit pattern for partial updates
        if not kwargs:
             logger.info(f"No fields provided for update on epic {epic_id}")
             return taiga_client_wrapper.api.epics.get(epic_id)

        # Get current epic data to retrieve version
        current_epic = taiga_client_wrapper.api.epics.get(epic_id)
        version = current_epic.get('version')
        if not version:
            raise ValueError(f"Could not determine version for epic {epic_id}")
            
        # Use edit method for partial updates with keyword arguments
        updated_epic = taiga_client_wrapper.api.epics.edit(
            epic_id=epic_id,
            version=version,
            **kwargs
        )
        logger.info(f"Epic {epic_id} update request sent.")
        return updated_epic
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating epic {epic_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating epic {epic_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating epic: {e}")


@mcp.tool("delete_epic", description="Deletes an epic by its ID.")
def delete_epic(session_id: str, epic_id: int) -> Dict[str, Any]:
    """Deletes an epic by ID."""
    logger.warning(
        f"Executing delete_epic ID {epic_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.delete(id=...)
        taiga_client_wrapper.api.epics.delete(id=epic_id)
        logger.info(f"Epic {epic_id} deleted successfully.")
        return {"status": "deleted", "epic_id": epic_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting epic {epic_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting epic {epic_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting epic: {e}")


@mcp.tool("assign_epic_to_user", description="Assigns a specific epic to a specific user.")
def assign_epic_to_user(session_id: str, epic_id: int, user_id: int) -> Dict[str, Any]:
    """Assigns an epic to a user."""
    logger.info(
        f"Executing assign_epic_to_user: Epic {epic_id} -> User {user_id}, session {session_id[:8]}...")
    # Delegate to update_epic
    return update_epic(session_id, epic_id, assigned_to=user_id)


@mcp.tool("unassign_epic_from_user", description="Unassigns a specific epic (sets assigned user to null).")
def unassign_epic_from_user(session_id: str, epic_id: int) -> Dict[str, Any]:
    """Unassigns an epic."""
    logger.info(
        f"Executing unassign_epic_from_user: Epic {epic_id}, session {session_id[:8]}...")
    # Delegate to update_epic
    return update_epic(session_id, epic_id, assigned_to=None)


# @mcp.tool("get_epic_statuses", description="Lists the available statuses for epics within a specific project.")
# def get_epic_statuses(session_id: str, project_id: int) -> List[Dict[str, Any]]:
#     """Retrieves the list of epic statuses for a project. (REMOVED - Resource not found in pytaigaclient)"""
#     logger.warning(f"get_epic_statuses called, but epic_statuses resource not found in pytaigaclient. Project: {project_id}")
#     raise NotImplementedError("Listing epic statuses is not currently supported by the pytaigaclient wrapper.")

# --- Milestone (Sprint) Tools ---

@mcp.tool("list_milestones", description="Lists milestones (sprints) within a specific project.")
def list_milestones(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Lists milestones for a project."""
    logger.info(
        f"Executing list_milestones for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.list(project_id=...)
        milestones = taiga_client_wrapper.api.milestones.list(project_id=project_id)
        # return [m.to_dict() for m in milestones] # Remove .to_dict()
        return milestones # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing milestones for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing milestones for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing milestones: {e}")


@mcp.tool("create_milestone", description="Creates a new milestone (sprint) within a project.")
def create_milestone(session_id: str, project_id: int, name: str, estimated_start: str, estimated_finish: str) -> Dict[str, Any]:
    """Creates a milestone. Requires project_id, name, estimated_start (YYYY-MM-DD), and estimated_finish (YYYY-MM-DD)."""
    logger.info(
        f"Executing create_milestone '{name}' in project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    if not all([name, estimated_start, estimated_finish]):
        raise ValueError(
            "Milestone requires name, estimated_start, and estimated_finish.")
    try:
        # Use pytaigaclient syntax: client.resource.create(...)
        milestone = taiga_client_wrapper.api.milestones.create(
            project=project_id,             # Changed project_id to project
            name=name,
            estimated_start=estimated_start,
            estimated_finish=estimated_finish
        )
        logger.info(
            f"Milestone '{name}' created successfully (ID: {milestone.get('id', 'N/A')}).")
        # return milestone.to_dict() # Remove .to_dict()
        return milestone # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error creating milestone '{name}': {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error creating milestone '{name}': {e}", exc_info=True)
        raise RuntimeError(f"Server error creating milestone: {e}")


@mcp.tool("get_milestone", description="Gets detailed information about a specific milestone by its ID.")
def get_milestone(session_id: str, milestone_id: int) -> Dict[str, Any]:
    """Retrieves milestone details by ID."""
    logger.info(
        f"Executing get_milestone ID {milestone_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Milestones expects milestone_id as a positional argument
        milestone = taiga_client_wrapper.api.milestones.get(milestone_id)
        # return milestone.to_dict() # Remove .to_dict()
        return milestone # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting milestone {milestone_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting milestone {milestone_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting milestone: {e}")


@mcp.tool("update_milestone", description="Updates details of an existing milestone.")
def update_milestone(session_id: str, milestone_id: int, **kwargs) -> Dict[str, Any]:
    """Updates a milestone. Pass fields to update as kwargs (e.g., name, estimated_start, estimated_finish)."""
    logger.info(
        f"Executing update_milestone ID {milestone_id} for session {session_id[:8]} with data: {kwargs}")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient edit pattern for partial updates
        if not kwargs:
             logger.info(f"No fields provided for update on milestone {milestone_id}")
             return taiga_client_wrapper.api.milestones.get(milestone_id)

        # Get current milestone data to retrieve version
        current_milestone = taiga_client_wrapper.api.milestones.get(milestone_id)
        version = current_milestone.get('version')
        if not version:
            raise ValueError(f"Could not determine version for milestone {milestone_id}")
            
        # Use edit method for partial updates with keyword arguments
        updated_milestone = taiga_client_wrapper.api.milestones.edit(
            milestone_id=milestone_id,
            version=version,
            **kwargs
        )
        logger.info(f"Milestone {milestone_id} update request sent.")
        return updated_milestone
    except TaigaException as e:
        logger.error(
            f"Taiga API error updating milestone {milestone_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error updating milestone {milestone_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error updating milestone: {e}")


@mcp.tool("delete_milestone", description="Deletes a milestone by its ID.")
def delete_milestone(session_id: str, milestone_id: int) -> Dict[str, Any]:
    """Deletes a milestone by ID."""
    logger.warning(
        f"Executing delete_milestone ID {milestone_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.resource.delete(id=...)
        taiga_client_wrapper.api.milestones.delete(id=milestone_id)
        logger.info(f"Milestone {milestone_id} deleted successfully.")
        return {"status": "deleted", "milestone_id": milestone_id}
    except TaigaException as e:
        logger.error(
            f"Taiga API error deleting milestone {milestone_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error deleting milestone {milestone_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error deleting milestone: {e}")


# @mcp.tool("get_milestone_stats", description="Gets statistics (total points, completed points, etc.) for a specific milestone.")
# def get_milestone_stats(session_id: str, milestone_id: int) -> Dict[str, Any]:
#     """Retrieves statistics for a milestone. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_milestone_stats called, but not supported by pytaigaclient. Milestone: {milestone_id}")
#     raise NotImplementedError("Getting milestone statistics is not currently supported by the pytaigaclient wrapper.")

# --- User Management Tools ---

@mcp.tool("get_project_members", description="Lists members of a specific project.")
def get_project_members(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Retrieves the list of members for a project."""
    logger.info(
        f"Executing get_project_members for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient memberships resource list method
        members = taiga_client_wrapper.api.memberships.list(project_id=project_id)
        # return [m.to_dict() for m in members] # Remove .to_dict()
        return members # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting members for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting members for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting project members: {e}")


@mcp.tool("invite_project_user", description="Invites a user to a project by email with a specific role.")
def invite_project_user(session_id: str, project_id: int, email: str, role_id: int) -> Dict[str, Any]:
    """Invites a user via email to join the project with the specified role ID."""
    logger.info(
        f"Executing invite_project_user {email} to project {project_id} (role {role_id}), session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    if not email:
        raise ValueError("Email cannot be empty.")
    try:
        # Use pytaigaclient memberships resource invite method
        # Check pytaigaclient signature for param names (project, email, role_id)
        invitation_result = taiga_client_wrapper.api.memberships.invite(
            project=project_id, email=email, role_id=role_id # Changed project_id to project
        )
        logger.info(f"Invitation request sent to {email} for project {project_id}.")
        # Return the result from the invite call (might be dict or status)
        return invitation_result if isinstance(invitation_result, dict) else {"status": "invited", "email": email, "details": invitation_result}
    except TaigaException as e:
        logger.error(
            f"Taiga API error inviting user {email} to project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error inviting user {email} to project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error inviting user: {e}")


# --- Wiki Tools ---

@mcp.tool("list_wiki_pages", description="Lists wiki pages within a specific project.")
def list_wiki_pages(session_id: str, project_id: int) -> List[Dict[str, Any]]:
    """Lists wiki pages for a project."""
    logger.info(
        f"Executing list_wiki_pages for project {project_id}, session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Use pytaigaclient syntax: client.wiki.list(project_id=...)
        pages = taiga_client_wrapper.api.wiki.list(project_id=project_id)
        # return [p.to_dict() for p in pages] # Remove .to_dict()
        return pages # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error listing wiki pages for project {project_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error listing wiki pages for project {project_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error listing wiki pages: {e}")


@mcp.tool("get_wiki_page", description="Gets a specific wiki page by its ID.")
def get_wiki_page(session_id: str, wiki_page_id: int) -> Dict[str, Any]:
    """Retrieves wiki page details by ID."""
    logger.info(
        f"Executing get_wiki_page ID {wiki_page_id} for session {session_id[:8]}...")
    taiga_client_wrapper = _get_authenticated_client(session_id) # Use wrapper variable name
    try:
        # Wiki expects wiki_page_id as a positional argument
        page = taiga_client_wrapper.api.wiki.get(wiki_page_id)
        # return page.to_dict() # Remove .to_dict()
        return page # Return directly
    except TaigaException as e:
        logger.error(
            f"Taiga API error getting wiki page {wiki_page_id}: {e}", exc_info=False)
        raise e
    except Exception as e:
        logger.error(
            f"Unexpected error getting wiki page {wiki_page_id}: {e}", exc_info=True)
        raise RuntimeError(f"Server error getting wiki page: {e}")


# @mcp.tool("get_wiki_page_by_slug", description="Gets a specific wiki page by its slug within a project.")
# def get_wiki_page_by_slug(session_id: str, project_id: int, slug: str) -> Dict[str, Any]:
#     """Retrieves wiki page details by project ID and slug. (REMOVED - Not directly supported by pytaigaclient)"""
#     logger.warning(f"get_wiki_page_by_slug called, but not supported by pytaigaclient. Project: {project_id}, Slug: {slug}")
#     raise NotImplementedError("Getting wiki pages by slug is not currently supported by the pytaigaclient wrapper.")

# --- Session Management Tools ---

@mcp.tool("logout", description="Invalidates the current session_id.")
def logout(session_id: str) -> Dict[str, Any]:
    """Logs out the current session, invalidating the session_id."""
    logger.info(f"Executing logout for session {session_id[:8]}...")
    # Remove from dict, return None if not found
    client_wrapper = active_sessions.pop(session_id, None) # Use consistent var name
    if client_wrapper:
        logger.info(f"Session {session_id[:8]} logged out successfully.")
        # No specific API logout call needed usually for token-based auth
        return {"status": "logged_out", "session_id": session_id}
    else:
        logger.warning(
            f"Attempted to log out non-existent session: {session_id}")
        return {"status": "session_not_found", "session_id": session_id}


@mcp.tool("session_status", description="Checks if the provided session_id is currently active and valid.")
def session_status(session_id: str) -> Dict[str, Any]:
    """Checks the validity of the current session_id."""
    logger.debug(
        f"Executing session_status check for session {session_id[:8]}...")
    client_wrapper = active_sessions.get(session_id) # Use consistent var name
    if client_wrapper and client_wrapper.is_authenticated:
        try:
            # Use pytaigaclient users.get_me() call
            me = client_wrapper.api.users.get_me()
            # Extract username from the returned dict
            username = me.get('username', 'Unknown')
            logger.debug(
                f"Session {session_id[:8]} is active for user {username}.")
            return {"status": "active", "session_id": session_id, "username": username}
        except TaigaException:
            logger.warning(
                f"Session {session_id[:8]} found but token seems invalid (API check failed).")
            # Clean up invalid session
            active_sessions.pop(session_id, None)
            return {"status": "inactive", "reason": "token_invalid", "session_id": session_id}
        except Exception as e: # Catch broader exceptions during the 'me' call
             logger.error(f"Unexpected error during session status check for {session_id[:8]}: {e}", exc_info=True)
             # Return a distinct status for unexpected errors during check
             return {"status": "error", "reason": "check_failed", "session_id": session_id}
    elif client_wrapper: # Client exists but not authenticated (shouldn't happen with current login logic)
        logger.warning(
            f"Session {session_id[:8]} exists but client wrapper is not authenticated.")
        return {"status": "inactive", "reason": "not_authenticated", "session_id": session_id}
    else: # Session ID not found
        logger.debug(f"Session {session_id[:8]} not found.")
        return {"status": "inactive", "reason": "not_found", "session_id": session_id}


# --- Health Check and Diagnostics Tools ---

@mcp.tool("health_check", description="Check Taiga API connectivity, session status, and server health. Returns detailed diagnostics for troubleshooting.")
def health_check() -> Dict[str, Any]:
    """
    Performs a comprehensive health check of the Taiga MCP server.
    
    Returns:
        Dictionary containing:
        - status: 'connected', 'disconnected', 'degraded', or 'unknown'
        - session_valid: Whether there's a valid session
        - api_reachable: Whether the Taiga API is reachable
        - message: Human-readable status message
        - latency_ms: API response latency in milliseconds
        - details: Additional diagnostic information
    """
    import time
    logger.info("Executing health_check...")
    
    result = {
        "status": "unknown",
        "session_valid": False,
        "api_reachable": False,
        "message": "",
        "latency_ms": None,
        "details": {},
        "timestamp": datetime.now().isoformat()
    }
    
    # Check if auto-login is configured
    taiga_host, taiga_username, _ = _get_auto_login_credentials()
    result["details"]["auto_login_configured"] = bool(taiga_host and taiga_username)
    result["details"]["host"] = taiga_host if taiga_host else "Not configured"
    
    # Check if we have an active session
    if _auto_session_id and _auto_session_id in active_sessions:
        client = active_sessions[_auto_session_id]
        result["details"]["session_id"] = _auto_session_id[:8] + "..."
        
        # Test the session
        start = time.perf_counter()
        try:
            is_valid = client.validate_session()
            latency = (time.perf_counter() - start) * 1000
            result["latency_ms"] = round(latency, 2)
            
            if is_valid:
                result["status"] = "connected"
                result["session_valid"] = True
                result["api_reachable"] = True
                result["message"] = "Taiga API is reachable and session is valid"
                
                # Check for degraded state (recent failures)
                if session_state.consecutive_failures > 0:
                    result["status"] = "degraded"
                    result["message"] = f"Connected but with {session_state.consecutive_failures} recent failures"
            else:
                result["status"] = "disconnected"
                result["session_valid"] = False
                result["api_reachable"] = True  # API responded, but session invalid
                result["message"] = "Session is invalid or expired"
                
        except (ConnectionError, TimeoutError, OSError) as e:
            latency = (time.perf_counter() - start) * 1000
            result["latency_ms"] = round(latency, 2)
            result["status"] = "disconnected"
            result["api_reachable"] = False
            result["message"] = f"Cannot reach Taiga API: {e}"
            
        except Exception as e:
            latency = (time.perf_counter() - start) * 1000
            result["latency_ms"] = round(latency, 2)
            result["status"] = "unknown"
            result["message"] = f"Health check error: {e}"
    else:
        # No active session
        if taiga_host:
            result["status"] = "disconnected"
            result["message"] = "No active session. Will authenticate on first tool call."
        else:
            result["status"] = "disconnected"
            result["message"] = "Auto-login not configured. Call login() or configure environment variables."
    
    # Add session state info
    result["details"]["session_state"] = session_state.to_dict()
    result["details"]["resilience_config"] = {
        "max_retries": resilience_config.max_retries,
        "retry_delay": resilience_config.retry_delay,
        "session_refresh_interval": resilience_config.session_refresh_interval
    }
    
    logger.info(f"Health check completed: {result['status']} - {result['message']}")
    return result


@mcp.tool("get_connection_status", description="Get current connection status and session statistics. Useful for monitoring and debugging.")
def get_connection_status() -> Dict[str, Any]:
    """
    Returns the current connection status and statistics.
    
    Returns:
        Dictionary containing:
        - connected: Whether currently connected
        - session_info: Current session information
        - statistics: Success/failure counts
        - config: Current resilience configuration
    """
    logger.debug("Executing get_connection_status...")
    
    # Determine connection state
    connected = False
    session_info = {
        "has_session": False,
        "session_id": None,
        "is_authenticated": False
    }
    
    if _auto_session_id and _auto_session_id in active_sessions:
        client = active_sessions[_auto_session_id]
        session_info["has_session"] = True
        session_info["session_id"] = _auto_session_id[:8] + "..."
        session_info["is_authenticated"] = client.is_authenticated
        connected = client.is_authenticated
        
        # Add connection info from client
        session_info.update(client.get_connection_info())
    
    result = {
        "connected": connected,
        "session_info": session_info,
        "statistics": session_state.to_dict(),
        "config": {
            "max_retries": resilience_config.max_retries,
            "retry_delay_seconds": resilience_config.retry_delay,
            "session_refresh_interval_seconds": resilience_config.session_refresh_interval,
        },
        "active_sessions_count": len(active_sessions),
        "timestamp": datetime.now().isoformat()
    }
    
    return result


@mcp.tool("force_reconnect", description="Force a reconnection to Taiga by invalidating the current session and re-authenticating.")
def force_reconnect() -> Dict[str, Any]:
    """
    Forces a reconnection to Taiga by clearing the current session and re-authenticating.
    Useful when the session is in a bad state.
    
    Returns:
        Dictionary with reconnection status
    """
    global _auto_session_id
    logger.info("Force reconnect requested...")
    
    # Clear current auto-session
    if _auto_session_id:
        old_session = _auto_session_id[:8] + "..."
        active_sessions.pop(_auto_session_id, None)
        _auto_session_id = None
        logger.info(f"Cleared old session: {old_session}")
    
    # Attempt to re-authenticate
    try:
        new_session = _auto_login_with_retry()
        if new_session:
            return {
                "status": "success",
                "message": "Successfully reconnected to Taiga",
                "session_id": new_session[:8] + "...",
                "timestamp": datetime.now().isoformat()
            }
        else:
            return {
                "status": "failed",
                "message": "Failed to reconnect. Check credentials and Taiga availability.",
                "is_retryable": True,
                "timestamp": datetime.now().isoformat()
            }
    except Exception as e:
        error = classify_exception(e)
        return {
            "status": "error",
            "message": str(e),
            "error_code": error.code.value,
            "is_retryable": error.is_retryable,
            "timestamp": datetime.now().isoformat()
        }


# --- Run the server ---
if __name__ == "__main__":
    mcp.run()
