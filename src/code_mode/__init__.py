# Code Execution Mode for MCP Taiga
# Implementation of Anthropic's Code Execution with MCP pattern
# 
# Architecture:
# - Layer 1: Discovery (discover_tools, search_tools)
# - Layer 2: Execution (execute_python_code with sandbox)
# - Layer 3: Data Operations (filter, aggregate, transform, sort)
# - Layer 5: Skills (save, list, load, execute, delete, update, stats)
#
# Domain tools are in TOOL_CATALOG and callable via callMCPTool() only

__version__ = "1.0.0"

