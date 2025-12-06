"""
Pydantic models for Tool Discovery (Layer 1)
"""
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field
from enum import Enum


class DetailLevel(str, Enum):
    """Detail level for tool discovery."""
    NAME = "name"
    SUMMARY = "summary"
    FULL = "full"


class ParameterInfo(BaseModel):
    """Information about a tool parameter."""
    type: str = Field(..., description="Parameter type")
    description: Optional[str] = Field(default=None, description="Parameter description")
    required: bool = Field(default=False, description="Whether parameter is required")
    default: Optional[Any] = Field(default=None, description="Default value if any")


class ToolInfo(BaseModel):
    """Information about a single tool."""
    name: str = Field(..., description="Tool name")
    description: Optional[str] = Field(default=None, description="Tool description")
    category: Optional[str] = Field(default=None, description="Tool category")
    parameters: Optional[Dict[str, ParameterInfo]] = Field(
        default=None, 
        description="Tool parameters (only included at 'full' detail level)"
    )
    returns: Optional[str] = Field(
        default=None,
        description="Return type description"
    )
    example: Optional[str] = Field(
        default=None,
        description="Example usage"
    )


class ToolDiscoveryResponse(BaseModel):
    """Response model for tool discovery."""
    total_tools: int = Field(..., description="Total number of tools available")
    categories: List[str] = Field(..., description="List of available categories")
    tools: Dict[str, Dict[str, ToolInfo]] = Field(
        ..., 
        description="Tools organized by category"
    )
    detail_level: DetailLevel = Field(..., description="Detail level of returned information")


class SearchToolsResponse(BaseModel):
    """Response model for tool search."""
    query: str = Field(..., description="Search query used")
    total_matches: int = Field(..., description="Number of matching tools")
    matches: Dict[str, Dict[str, ToolInfo]] = Field(
        ...,
        description="Matching tools organized by category"
    )
    detail_level: DetailLevel = Field(..., description="Detail level of returned information")

