"""
Pydantic models for Skills System (Layer 5)
"""
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class SkillParameter(BaseModel):
    """Definition of a skill parameter."""
    name: str = Field(..., description="Parameter name")
    type: str = Field(..., description="Parameter type")
    description: Optional[str] = Field(default=None, description="Parameter description")
    required: bool = Field(default=False, description="Whether parameter is required")
    default: Optional[Any] = Field(default=None, description="Default value")


class SkillMetadata(BaseModel):
    """Metadata about a skill."""
    skill_id: str = Field(..., description="Unique skill identifier")
    name: str = Field(..., description="Human-readable skill name")
    description: str = Field(..., description="What the skill does")
    version: str = Field(default="1.0.0", description="Skill version")
    author: Optional[str] = Field(default=None, description="Skill author")
    tags: List[str] = Field(default_factory=list, description="Tags for categorization")
    created_at: datetime = Field(default_factory=datetime.now, description="Creation timestamp")
    updated_at: datetime = Field(default_factory=datetime.now, description="Last update timestamp")
    usage_count: int = Field(default=0, description="Number of times executed")
    success_count: int = Field(default=0, description="Number of successful executions")


class SkillDefinition(BaseModel):
    """Complete skill definition."""
    metadata: SkillMetadata
    code: str = Field(..., description="Python code for the skill")
    parameters: List[SkillParameter] = Field(
        default_factory=list, 
        description="Skill parameters"
    )
    example_usage: Optional[str] = Field(default=None, description="Example usage")


class SaveSkillRequest(BaseModel):
    """Request to save a skill."""
    skill_id: str = Field(..., description="Unique skill identifier (e.g., 'bulk-create-tasks')")
    name: str = Field(..., description="Human-readable skill name")
    description: str = Field(..., description="What the skill does")
    code: str = Field(..., description="Python code for the skill")
    tags: List[str] = Field(default_factory=list, description="Tags for categorization")
    parameters: List[SkillParameter] = Field(
        default_factory=list,
        description="Skill parameters"
    )
    example_usage: Optional[str] = Field(default=None, description="Example usage")
    author: Optional[str] = Field(default=None, description="Skill author")


class SaveSkillResult(BaseModel):
    """Result of saving a skill."""
    success: bool
    skill_id: str
    version: str
    path: str
    message: str


class LoadSkillResult(BaseModel):
    """Result of loading a skill."""
    success: bool
    skill: Optional[SkillDefinition] = None
    error: Optional[str] = None


class ListSkillsResult(BaseModel):
    """Result of listing skills."""
    total_skills: int
    skills: List[SkillMetadata]


class ExecuteSkillResult(BaseModel):
    """Result of executing a skill."""
    success: bool
    skill_id: str
    output: str = ""
    error: Optional[str] = None
    execution_time: float = 0.0


class SkillStats(BaseModel):
    """Statistics about skills."""
    total_skills: int = Field(default=0, description="Total number of skills")
    total_executions: int = Field(default=0, description="Total execution count")
    total_successes: int = Field(default=0, description="Total successful executions")
    success_rate: float = Field(default=0.0, description="Overall success rate")
    tags: Dict[str, int] = Field(default_factory=dict, description="Tag counts")
    most_used: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Most frequently used skills"
    )

