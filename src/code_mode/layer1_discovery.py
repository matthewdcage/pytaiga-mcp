"""
Layer 1: Tool Discovery & Introspection

Provides progressive disclosure of available tools without context bloat.
Agents discover tools on-demand instead of receiving all definitions upfront.

Tools:
- discover_tools_registry: Browse tools by category with detail levels
- search_tools_registry: Search tools by name/description
- list_tool_categories: List all available categories
- get_tool_registry_stats: Get statistics about available tools
"""
from typing import Optional, Dict, Any, List, Literal
import logging

from .tool_catalog import get_tool_catalog, get_tool_count, get_categories
from .models.discovery import (
    ToolDiscoveryResponse, ToolInfo, DetailLevel,
    SearchToolsResponse, ParameterInfo
)

logger = logging.getLogger(__name__)


def _filter_tool_by_detail(
    tool_info: Dict[str, Any], 
    detail_level: DetailLevel
) -> Dict[str, Any]:
    """
    Filter tool information based on requested detail level.
    
    - name: Just the tool name (minimal context)
    - summary: Name + description (medium context)
    - full: All metadata except function reference (full context)
    """
    if detail_level == DetailLevel.NAME:
        return {"name": tool_info["name"]}
    
    elif detail_level == DetailLevel.SUMMARY:
        return {
            "name": tool_info["name"],
            "description": tool_info.get("description", "")
        }
    
    else:  # FULL
        # Return everything except 'function' reference
        return {
            k: v for k, v in tool_info.items() 
            if k != "function"
        }


def discover_tools_registry(
    category: Optional[str] = None,
    detail_level: Literal["name", "summary", "full"] = "summary",
    limit: int = 50
) -> Dict[str, Any]:
    """
    Discover available Taiga tools by category or tags.
    Use this FIRST to find relevant tools before writing code.
    
    Args:
        category: Filter by category (auth, projects, user_stories, tasks, 
                  issues, epics, milestones, members, wiki)
        detail_level: Level of detail - 'name' (smallest), 'summary', 'full'
        limit: Maximum number of tools to return (default 50)
        
    Returns:
        Dictionary with total_tools, categories, and tools organized by category
        
    Example:
        # Get all project tools with summaries
        discover_tools_registry(category='projects', detail_level='summary')
        
        # Get just tool names for quick reference
        discover_tools_registry(detail_level='name')
    """
    logger.info(f"Discovering tools: category={category}, detail_level={detail_level}")
    
    catalog = get_tool_catalog()
    level = DetailLevel(detail_level)
    
    result_tools: Dict[str, Dict[str, Any]] = {}
    total_count = 0
    
    for cat_name, tools in catalog.items():
        # Filter by category if specified
        if category and cat_name != category:
            continue
            
        result_tools[cat_name] = {}
        
        for tool_name, tool_info in tools.items():
            if total_count >= limit:
                break
                
            result_tools[cat_name][tool_name] = _filter_tool_by_detail(
                tool_info, level
            )
            total_count += 1
        
        if total_count >= limit:
            break
    
    # Remove empty categories
    result_tools = {k: v for k, v in result_tools.items() if v}
    
    return {
        "total_tools": total_count,
        "categories": list(result_tools.keys()),
        "tools": result_tools,
        "detail_level": detail_level
    }


def search_tools_registry(
    query: str,
    category: Optional[str] = None,
    fuzzy: bool = True,
    limit: int = 20
) -> Dict[str, Any]:
    """
    Search for tools using natural language query across tool names, 
    descriptions, and tags.
    
    Args:
        query: Search query (e.g., 'create task', 'list projects', 'milestone')
        category: Optional filter by category
        fuzzy: Whether to use fuzzy matching (default True)
        limit: Maximum results (default 20)
        
    Returns:
        Dictionary with matching tools organized by category
        
    Example:
        # Find tools related to creating tasks
        search_tools_registry(query='create task')
        
        # Find all list/get operations in projects
        search_tools_registry(query='list', category='projects')
    """
    logger.info(f"Searching tools: query='{query}', category={category}")
    
    catalog = get_tool_catalog()
    query_lower = query.lower()
    query_words = query_lower.split()
    
    matches: Dict[str, Dict[str, Any]] = {}
    total_matches = 0
    
    for cat_name, tools in catalog.items():
        # Filter by category if specified
        if category and cat_name != category:
            continue
            
        for tool_name, tool_info in tools.items():
            if total_matches >= limit:
                break
            
            # Check tool name
            name_lower = tool_name.lower()
            description_lower = tool_info.get("description", "").lower()
            
            # Match logic
            matched = False
            
            if fuzzy:
                # Fuzzy: any query word in name or description
                for word in query_words:
                    if word in name_lower or word in description_lower:
                        matched = True
                        break
            else:
                # Exact: full query in name or description
                if query_lower in name_lower or query_lower in description_lower:
                    matched = True
            
            if matched:
                if cat_name not in matches:
                    matches[cat_name] = {}
                
                # Return summary level for search results
                matches[cat_name][tool_name] = {
                    "name": tool_info["name"],
                    "description": tool_info.get("description", ""),
                    "category": cat_name
                }
                total_matches += 1
        
        if total_matches >= limit:
            break
    
    return {
        "query": query,
        "total_matches": total_matches,
        "matches": matches,
        "detail_level": "summary"
    }


def list_tool_categories() -> Dict[str, Any]:
    """
    List all available tool categories with counts.
    Use this to get an overview of available capabilities.
    
    Returns:
        Dictionary with categories and their tool counts
        
    Example:
        list_tool_categories()
        # Returns: {'categories': {'auth': 3, 'projects': 7, ...}, 'total': 55}
    """
    catalog = get_tool_catalog()
    
    categories = {
        cat_name: len(tools) 
        for cat_name, tools in catalog.items()
    }
    
    return {
        "categories": categories,
        "total_categories": len(categories),
        "total_tools": sum(categories.values())
    }


def get_tool_registry_stats() -> Dict[str, Any]:
    """
    Get statistics about the tool registry including total tools, 
    categories, and capabilities.
    
    Returns:
        Dictionary with registry statistics
        
    Example:
        get_tool_registry_stats()
        # Returns detailed stats about available tools
    """
    catalog = get_tool_catalog()
    
    categories_info = {}
    total_tools = 0
    
    for cat_name, tools in catalog.items():
        tool_names = list(tools.keys())
        categories_info[cat_name] = {
            "count": len(tools),
            "tools": tool_names[:5] if len(tool_names) > 5 else tool_names,  # First 5 only
            "has_more": len(tool_names) > 5
        }
        total_tools += len(tools)
    
    return {
        "total_tools": total_tools,
        "total_categories": len(categories_info),
        "categories": categories_info,
        "capabilities": [
            "Project Management (CRUD operations)",
            "User Stories & Epics",
            "Tasks & Issues",
            "Milestones/Sprints",
            "Team Members & Invitations",
            "Wiki Pages"
        ]
    }

