"""
Pydantic models for Code Execution (Layer 2)
"""
from typing import Optional, Literal, Any, Dict
from pydantic import BaseModel, Field


class ExecuteCodeRequest(BaseModel):
    """Request model for code execution."""
    code: str = Field(..., description="Python code to execute in sandbox")
    max_iterations: int = Field(
        default=10000, 
        ge=1, 
        le=100000,
        description="Maximum loop iterations allowed"
    )
    timeout: int = Field(
        default=30,
        ge=1,
        le=300,
        description="Maximum execution time in seconds"
    )


class ExecutionResult(BaseModel):
    """Result model for code execution."""
    success: bool = Field(..., description="Whether execution completed successfully")
    output: str = Field(default="", description="Captured stdout from execution")
    error: Optional[str] = Field(default=None, description="Error message if execution failed")
    error_type: Optional[Literal[
        "execution", 
        "timeout", 
        "iteration_limit", 
        "syntax_error",
        "runtime_error",
        "tool_error"
    ]] = Field(default=None, description="Type of error that occurred")
    execution_time: float = Field(default=0.0, description="Execution time in seconds")
    tool_calls: int = Field(default=0, description="Number of tool calls made during execution")


class ToolCallRequest(BaseModel):
    """Internal model for tool call requests via IPC."""
    tool_name: str
    args: Dict[str, Any]
    call_id: str


class ToolCallResponse(BaseModel):
    """Internal model for tool call responses via IPC."""
    call_id: str
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None

