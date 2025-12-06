"""
Layer 5: Skills & Learning

Enable agents to persist and reuse proven code patterns.
Build a library of skills over time for repeated tasks.

Tools:
- save_code_skill: Save a reusable code pattern
- load_code_skill: Load a saved skill by ID
- list_code_skills: List available skills
- execute_code_skill: Execute a saved skill with parameters
- delete_code_skill: Delete a saved skill
- get_code_skills_stats: Get statistics about skills
"""
from typing import Optional, List, Dict, Any
import logging

from .services.skills_service import get_skills_service
from .models.skills import (
    SkillParameter, SaveSkillRequest, SaveSkillResult,
    LoadSkillResult, ListSkillsResult, ExecuteSkillResult, SkillStats
)

logger = logging.getLogger(__name__)


def save_code_skill(
    skill_id: str,
    name: str,
    description: str,
    code: str,
    tags: List[str],
    parameters: Optional[List[Dict[str, Any]]] = None,
    example_usage: Optional[str] = None,
    author: Optional[str] = None
) -> Dict[str, Any]:
    """
    Save Python code as a reusable skill.
    Build a library of proven patterns over time.
    
    Args:
        skill_id: Unique identifier (e.g., 'bulk-create-tasks')
        name: Human-readable name
        description: What the skill does
        code: Python code for the skill
        tags: Tags for categorization and search
        parameters: Optional parameter definitions
        example_usage: Optional usage example
        author: Optional author name
        
    Returns:
        Dictionary with save status and path
        
    Example:
        save_code_skill(
            skill_id='create-sprint-tasks',
            name='Create Sprint Tasks',
            description='Creates a set of standard tasks for a new sprint',
            code='''
            async def create_sprint_tasks(project_id, sprint_name, tasks):
                results = []
                for task in tasks:
                    result = await callMCPTool('create_task', {
                        'project_id': project_id,
                        'subject': f"[{sprint_name}] {task}"
                    })
                    results.append(result)
                return results
            ''',
            tags=['sprint', 'tasks', 'automation']
        )
    """
    logger.info(f"Saving skill: {skill_id}")
    
    # Convert parameter dicts to SkillParameter objects
    params = []
    if parameters:
        for p in parameters:
            params.append(SkillParameter(
                name=p.get("name", ""),
                type=p.get("type", "any"),
                description=p.get("description"),
                required=p.get("required", False),
                default=p.get("default")
            ))
    
    request = SaveSkillRequest(
        skill_id=skill_id,
        name=name,
        description=description,
        code=code,
        tags=tags,
        parameters=params,
        example_usage=example_usage,
        author=author
    )
    
    service = get_skills_service()
    result = service.save_skill(request)
    
    return {
        "success": result.success,
        "skill_id": result.skill_id,
        "version": result.version,
        "path": result.path,
        "message": result.message
    }


def load_code_skill(skill_id: str) -> Dict[str, Any]:
    """
    Load a saved skill by ID with all its metadata and code.
    
    Args:
        skill_id: Skill identifier
        
    Returns:
        Dictionary with skill code and metadata
        
    Example:
        skill = load_code_skill('create-sprint-tasks')
        # Then use skill['code'] in execute_python_code()
    """
    logger.info(f"Loading skill: {skill_id}")
    
    service = get_skills_service()
    result = service.load_skill(skill_id)
    
    if not result.success:
        return {
            "success": False,
            "error": result.error
        }
    
    skill = result.skill
    return {
        "success": True,
        "skill_id": skill.metadata.skill_id,
        "name": skill.metadata.name,
        "description": skill.metadata.description,
        "version": skill.metadata.version,
        "code": skill.code,
        "parameters": [
            {
                "name": p.name,
                "type": p.type,
                "description": p.description,
                "required": p.required,
                "default": p.default
            }
            for p in skill.parameters
        ],
        "example_usage": skill.example_usage,
        "tags": skill.metadata.tags,
        "author": skill.metadata.author,
        "usage_count": skill.metadata.usage_count,
        "success_count": skill.metadata.success_count
    }


def list_code_skills(
    tags: Optional[List[str]] = None,
    search: Optional[str] = None,
    author: Optional[str] = None,
    limit: int = 50,
    sort_by: str = "created_at",
    order: str = "desc"
) -> Dict[str, Any]:
    """
    List saved skills with optional filtering by tags, author, or search query.
    
    Args:
        tags: Filter by tags
        search: Search in name and description
        author: Filter by author
        limit: Maximum results (default 50)
        sort_by: Sort field (created_at, usage_count, name)
        order: Sort order (asc or desc)
        
    Returns:
        Dictionary with list of skills
        
    Example:
        # List all automation skills
        list_code_skills(tags=['automation'])
        
        # Search for task-related skills
        list_code_skills(search='task')
    """
    logger.info(f"Listing skills: tags={tags}, search={search}")
    
    service = get_skills_service()
    result = service.list_skills(tags=tags, search=search, limit=limit)
    
    skills = []
    for s in result.skills:
        # Filter by author if specified
        if author and s.author != author:
            continue
            
        skills.append({
            "skill_id": s.skill_id,
            "name": s.name,
            "description": s.description,
            "version": s.version,
            "tags": s.tags,
            "author": s.author,
            "usage_count": s.usage_count,
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat()
        })
    
    # Apply sorting
    if sort_by == "usage_count":
        skills.sort(key=lambda x: x["usage_count"], reverse=(order == "desc"))
    elif sort_by == "name":
        skills.sort(key=lambda x: x["name"].lower(), reverse=(order == "desc"))
    # Default sort by created_at is already applied
    
    return {
        "total_skills": len(skills),
        "skills": skills[:limit]
    }


def execute_code_skill(
    skill_id: str,
    parameters: Optional[Dict[str, Any]] = None,
    max_iterations: int = 10000,
    timeout: int = 30
) -> Dict[str, Any]:
    """
    Execute a saved skill with optional parameters.
    Updates usage statistics automatically.
    
    Args:
        skill_id: Skill identifier
        parameters: Optional parameters to pass
        max_iterations: Maximum loop iterations
        timeout: Maximum execution time
        
    Returns:
        Dictionary with execution result
        
    Example:
        execute_code_skill(
            skill_id='create-sprint-tasks',
            parameters={
                'project_id': 123,
                'sprint_name': 'Sprint 5',
                'tasks': ['Design', 'Implementation', 'Testing']
            }
        )
    """
    logger.info(f"Executing skill: {skill_id}")
    
    # Load the skill
    service = get_skills_service()
    load_result = service.load_skill(skill_id)
    
    if not load_result.success:
        return {
            "success": False,
            "skill_id": skill_id,
            "error": load_result.error,
            "output": "",
            "execution_time": 0.0
        }
    
    skill = load_result.skill
    
    # Build code with parameters
    code = skill.code
    if parameters:
        # Inject parameters as variables
        param_code = "\n".join(
            f"{k} = {repr(v)}" for k, v in parameters.items()
        )
        code = f"{param_code}\n\n{code}"
    
    # Execute using layer 2
    # Import here to avoid circular dependency
    from .layer2_execution import execute_python_code
    
    result = execute_python_code(
        code=code,
        max_iterations=max_iterations,
        timeout=timeout
    )
    
    # Update usage stats
    service.update_usage_stats(skill_id, result.get("success", False))
    
    return {
        "success": result.get("success", False),
        "skill_id": skill_id,
        "output": result.get("output", ""),
        "error": result.get("error"),
        "execution_time": result.get("execution_time", 0.0)
    }


def delete_code_skill(skill_id: str) -> Dict[str, Any]:
    """
    Delete a saved skill.
    
    Args:
        skill_id: Skill to delete
        
    Returns:
        Dictionary with deletion status
    """
    logger.info(f"Deleting skill: {skill_id}")
    
    service = get_skills_service()
    return service.delete_skill(skill_id)


def get_code_skills_stats() -> Dict[str, Any]:
    """
    Get statistics about the skills system including usage counts and success rates.
    
    Returns:
        Dictionary with skills statistics
    """
    logger.info("Getting skills statistics")
    
    service = get_skills_service()
    stats = service.get_stats()
    
    return {
        "total_skills": stats.total_skills,
        "total_executions": stats.total_executions,
        "total_successes": stats.total_successes,
        "success_rate": stats.success_rate,
        "tags": stats.tags,
        "most_used": stats.most_used
    }

