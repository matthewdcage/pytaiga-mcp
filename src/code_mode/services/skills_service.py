"""
Skills Service - Persistent storage and management of reusable code patterns.

Handles:
- Saving skills to filesystem
- Loading skills by ID
- Listing available skills
- Tracking skill usage statistics
- Skill versioning
"""
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime
import json
import logging

from ..models.skills import (
    SkillMetadata, SkillDefinition, SkillParameter,
    SaveSkillRequest, SaveSkillResult,
    LoadSkillResult, ListSkillsResult,
    SkillStats
)

logger = logging.getLogger(__name__)


class SkillsService:
    """
    Service for managing persistent skills.
    
    Skills are stored as JSON files in the workspace/skills directory.
    """
    
    def __init__(self, skills_dir: Optional[Path] = None):
        """
        Initialize skills service.
        
        Args:
            skills_dir: Directory to store skills. Defaults to workspace/skills
        """
        if skills_dir is None:
            # Default to workspace/skills relative to project root
            self.skills_dir = Path(__file__).parent.parent.parent.parent / "workspace" / "skills"
        else:
            self.skills_dir = Path(skills_dir)
        
        # Ensure directory exists
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Skills service initialized with directory: {self.skills_dir}")
    
    def _skill_path(self, skill_id: str) -> Path:
        """Get the file path for a skill."""
        # Sanitize skill_id to prevent path traversal
        safe_id = "".join(c for c in skill_id if c.isalnum() or c in "-_")
        return self.skills_dir / f"{safe_id}.json"
    
    def save_skill(self, request: SaveSkillRequest) -> SaveSkillResult:
        """
        Save a skill to persistent storage.
        
        Args:
            request: SaveSkillRequest with skill details
            
        Returns:
            SaveSkillResult with save status
        """
        skill_path = self._skill_path(request.skill_id)
        
        # Check if updating existing skill
        existing_version = "1.0.0"
        if skill_path.exists():
            try:
                with open(skill_path, 'r') as f:
                    existing = json.load(f)
                    existing_version = existing.get("metadata", {}).get("version", "1.0.0")
                    # Bump version
                    parts = existing_version.split(".")
                    parts[-1] = str(int(parts[-1]) + 1)
                    existing_version = ".".join(parts)
            except Exception:
                pass
        
        # Build skill definition
        metadata = SkillMetadata(
            skill_id=request.skill_id,
            name=request.name,
            description=request.description,
            version=existing_version,
            author=request.author,
            tags=request.tags,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            usage_count=0,
            success_count=0
        )
        
        skill = SkillDefinition(
            metadata=metadata,
            code=request.code,
            parameters=request.parameters,
            example_usage=request.example_usage
        )
        
        # Save to file
        try:
            skill_data = {
                "metadata": {
                    "skill_id": skill.metadata.skill_id,
                    "name": skill.metadata.name,
                    "description": skill.metadata.description,
                    "version": skill.metadata.version,
                    "author": skill.metadata.author,
                    "tags": skill.metadata.tags,
                    "created_at": skill.metadata.created_at.isoformat(),
                    "updated_at": skill.metadata.updated_at.isoformat(),
                    "usage_count": skill.metadata.usage_count,
                    "success_count": skill.metadata.success_count
                },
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
                "example_usage": skill.example_usage
            }
            
            with open(skill_path, 'w') as f:
                json.dump(skill_data, f, indent=2)
            
            logger.info(f"Skill '{request.skill_id}' saved successfully (v{existing_version})")
            
            return SaveSkillResult(
                success=True,
                skill_id=request.skill_id,
                version=existing_version,
                path=str(skill_path),
                message=f"Skill '{request.name}' saved successfully"
            )
            
        except Exception as e:
            logger.error(f"Failed to save skill '{request.skill_id}': {e}")
            return SaveSkillResult(
                success=False,
                skill_id=request.skill_id,
                version="0.0.0",
                path="",
                message=f"Failed to save skill: {str(e)}"
            )
    
    def load_skill(self, skill_id: str) -> LoadSkillResult:
        """
        Load a skill from storage.
        
        Args:
            skill_id: Unique skill identifier
            
        Returns:
            LoadSkillResult with skill data or error
        """
        skill_path = self._skill_path(skill_id)
        
        if not skill_path.exists():
            return LoadSkillResult(
                success=False,
                skill=None,
                error=f"Skill '{skill_id}' not found"
            )
        
        try:
            with open(skill_path, 'r') as f:
                data = json.load(f)
            
            metadata = SkillMetadata(
                skill_id=data["metadata"]["skill_id"],
                name=data["metadata"]["name"],
                description=data["metadata"]["description"],
                version=data["metadata"]["version"],
                author=data["metadata"].get("author"),
                tags=data["metadata"].get("tags", []),
                created_at=datetime.fromisoformat(data["metadata"]["created_at"]),
                updated_at=datetime.fromisoformat(data["metadata"]["updated_at"]),
                usage_count=data["metadata"].get("usage_count", 0),
                success_count=data["metadata"].get("success_count", 0)
            )
            
            parameters = [
                SkillParameter(
                    name=p["name"],
                    type=p["type"],
                    description=p.get("description"),
                    required=p.get("required", False),
                    default=p.get("default")
                )
                for p in data.get("parameters", [])
            ]
            
            skill = SkillDefinition(
                metadata=metadata,
                code=data["code"],
                parameters=parameters,
                example_usage=data.get("example_usage")
            )
            
            return LoadSkillResult(
                success=True,
                skill=skill,
                error=None
            )
            
        except Exception as e:
            logger.error(f"Failed to load skill '{skill_id}': {e}")
            return LoadSkillResult(
                success=False,
                skill=None,
                error=f"Failed to load skill: {str(e)}"
            )
    
    def list_skills(
        self,
        tags: Optional[List[str]] = None,
        search: Optional[str] = None,
        limit: int = 50
    ) -> ListSkillsResult:
        """
        List available skills with optional filtering.
        
        Args:
            tags: Filter by tags
            search: Search in name and description
            limit: Maximum results
            
        Returns:
            ListSkillsResult with list of skill metadata
        """
        skills: List[SkillMetadata] = []
        
        for skill_file in self.skills_dir.glob("*.json"):
            try:
                with open(skill_file, 'r') as f:
                    data = json.load(f)
                
                metadata = SkillMetadata(
                    skill_id=data["metadata"]["skill_id"],
                    name=data["metadata"]["name"],
                    description=data["metadata"]["description"],
                    version=data["metadata"]["version"],
                    author=data["metadata"].get("author"),
                    tags=data["metadata"].get("tags", []),
                    created_at=datetime.fromisoformat(data["metadata"]["created_at"]),
                    updated_at=datetime.fromisoformat(data["metadata"]["updated_at"]),
                    usage_count=data["metadata"].get("usage_count", 0),
                    success_count=data["metadata"].get("success_count", 0)
                )
                
                # Apply filters
                if tags:
                    if not any(t in metadata.tags for t in tags):
                        continue
                
                if search:
                    search_lower = search.lower()
                    if (search_lower not in metadata.name.lower() and
                        search_lower not in metadata.description.lower()):
                        continue
                
                skills.append(metadata)
                
                if len(skills) >= limit:
                    break
                    
            except Exception as e:
                logger.warning(f"Failed to read skill file {skill_file}: {e}")
                continue
        
        # Sort by updated_at descending
        skills.sort(key=lambda s: s.updated_at, reverse=True)
        
        return ListSkillsResult(
            total_skills=len(skills),
            skills=skills
        )
    
    def delete_skill(self, skill_id: str) -> Dict[str, Any]:
        """
        Delete a skill from storage.
        
        Args:
            skill_id: Skill to delete
            
        Returns:
            Status dictionary
        """
        skill_path = self._skill_path(skill_id)
        
        if not skill_path.exists():
            return {
                "success": False,
                "error": f"Skill '{skill_id}' not found"
            }
        
        try:
            skill_path.unlink()
            logger.info(f"Skill '{skill_id}' deleted successfully")
            return {
                "success": True,
                "message": f"Skill '{skill_id}' deleted"
            }
        except Exception as e:
            logger.error(f"Failed to delete skill '{skill_id}': {e}")
            return {
                "success": False,
                "error": f"Failed to delete skill: {str(e)}"
            }
    
    def update_usage_stats(self, skill_id: str, success: bool) -> None:
        """
        Update usage statistics for a skill.
        
        Args:
            skill_id: Skill to update
            success: Whether the execution was successful
        """
        skill_path = self._skill_path(skill_id)
        
        if not skill_path.exists():
            return
        
        try:
            with open(skill_path, 'r') as f:
                data = json.load(f)
            
            data["metadata"]["usage_count"] = data["metadata"].get("usage_count", 0) + 1
            if success:
                data["metadata"]["success_count"] = data["metadata"].get("success_count", 0) + 1
            
            with open(skill_path, 'w') as f:
                json.dump(data, f, indent=2)
                
        except Exception as e:
            logger.warning(f"Failed to update usage stats for '{skill_id}': {e}")
    
    def get_stats(self) -> SkillStats:
        """
        Get overall statistics about saved skills.
        
        Returns:
            SkillStats with aggregate statistics
        """
        total_skills = 0
        total_executions = 0
        total_successes = 0
        tag_counts: Dict[str, int] = {}
        usage_data: List[Dict[str, Any]] = []
        
        for skill_file in self.skills_dir.glob("*.json"):
            try:
                with open(skill_file, 'r') as f:
                    data = json.load(f)
                
                total_skills += 1
                usage = data["metadata"].get("usage_count", 0)
                successes = data["metadata"].get("success_count", 0)
                
                total_executions += usage
                total_successes += successes
                
                # Count tags
                for tag in data["metadata"].get("tags", []):
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
                
                # Track usage for most-used
                usage_data.append({
                    "skill_id": data["metadata"]["skill_id"],
                    "name": data["metadata"]["name"],
                    "usage_count": usage
                })
                
            except Exception:
                continue
        
        # Sort by usage and get top 5
        usage_data.sort(key=lambda x: x["usage_count"], reverse=True)
        most_used = usage_data[:5]
        
        success_rate = (total_successes / total_executions * 100) if total_executions > 0 else 0.0
        
        return SkillStats(
            total_skills=total_skills,
            total_executions=total_executions,
            total_successes=total_successes,
            success_rate=round(success_rate, 2),
            tags=tag_counts,
            most_used=most_used
        )


# Global instance
_skills_service: Optional[SkillsService] = None


def get_skills_service() -> SkillsService:
    """Get or create the global skills service instance."""
    global _skills_service
    if _skills_service is None:
        _skills_service = SkillsService()
    return _skills_service

