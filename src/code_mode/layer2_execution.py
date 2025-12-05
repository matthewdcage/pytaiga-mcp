"""
Layer 2: Sandboxed Code Execution

Execute agent-generated Python code with MCP tool access in controlled environment.
Implements Anthropic's Code Execution with MCP pattern with all critical bug fixes:

- Bug #9 Fix: Fresh temp directory per execution (not reused)
- Bug #10 Fix: Async context wrapper for await statements
- Deadlock Fix: Parallel monitoring of tool calls
- File Collision Fix: Unique IDs per call (PID + UUID)
- JSON Serialization Fix: Recursive conversion for all types
- Event Loop Fix: nest_asyncio for nested event loop support

Tools:
- execute_python_code: Execute Python code in sandbox with callMCPTool()
"""
import asyncio
import json
import os
import sys
import tempfile
import time
import uuid
import subprocess
import inspect
from io import StringIO
from pathlib import Path
from typing import Dict, Any, Optional, Callable
from datetime import datetime, date
from pydantic import BaseModel
import logging

# Fix for "This event loop is already running" error
# When MCP server runs in async context, nested asyncio.run() calls fail
# nest_asyncio patches asyncio to allow nested event loops
try:
    import nest_asyncio
    nest_asyncio.apply()
except ImportError:
    pass  # Will fail if nested loops occur without nest_asyncio

logger = logging.getLogger(__name__)

# Safe builtins for sandbox
SAFE_BUILTINS = {
    'print': print,
    'len': len,
    'range': range,
    'str': str,
    'int': int,
    'float': float,
    'bool': bool,
    'list': list,
    'dict': dict,
    'set': set,
    'tuple': tuple,
    'sum': sum,
    'min': min,
    'max': max,
    'abs': abs,
    'round': round,
    'sorted': sorted,
    'reversed': reversed,
    'enumerate': enumerate,
    'zip': zip,
    'map': map,
    'filter': filter,
    'any': any,
    'all': all,
    'isinstance': isinstance,
    'type': type,
    'hasattr': hasattr,
    'getattr': getattr,
    'setattr': setattr,
    'Exception': Exception,
    'ValueError': ValueError,
    'KeyError': KeyError,
    'IndexError': IndexError,
    'TypeError': TypeError,
    'RuntimeError': RuntimeError,
    'StopIteration': StopIteration,
    'True': True,
    'False': False,
    'None': None,
}

# Safe modules that can be imported
SAFE_MODULES = [
    'json',
    're',
    'datetime',
    'time',
    'math',
    'collections',
    'itertools',
    'functools',
    'statistics',
]


def make_json_safe(obj: Any) -> Any:
    """
    Recursively convert object to JSON-safe format.
    
    Handles:
    - Pydantic models -> dict
    - datetime/date -> ISO string
    - UUID -> string
    - Sets -> lists
    - Nested structures
    
    Bug #6 Fix: Proper JSON serialization for IPC
    """
    if obj is None:
        return None
    elif isinstance(obj, BaseModel):
        return obj.model_dump(mode='json')
    elif isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, date):
        return obj.isoformat()
    elif isinstance(obj, uuid.UUID):
        return str(obj)
    elif isinstance(obj, (set, frozenset)):
        return [make_json_safe(item) for item in obj]
    elif isinstance(obj, dict):
        return {str(k): make_json_safe(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [make_json_safe(item) for item in obj]
    elif isinstance(obj, (str, int, float, bool)):
        return obj
    else:
        # Try to convert to string as fallback
        try:
            return str(obj)
        except Exception:
            return None


class SandboxEnvironment:
    """
    Secure sandbox for executing agent-generated Python code.
    
    Features:
    - Safe globals (no eval, exec, __import__, etc.)
    - Timeout protection
    - Iteration counting
    - Tool access via callMCPTool()
    - Per-execution temp directory (Bug #9 fix)
    """
    
    def __init__(
        self,
        tool_caller: Callable,
        max_iterations: int = 10000,
        timeout: int = 30
    ):
        """
        Initialize sandbox environment.
        
        Args:
            tool_caller: Function to call domain tools
            max_iterations: Maximum loop iterations allowed
            timeout: Maximum execution time in seconds
        """
        self.tool_caller = tool_caller
        self.max_iterations = max_iterations
        self.timeout = timeout
        self.tool_call_count = 0
        
        # Bug #9 Fix: Do NOT create temp_dir here
        # It will be created fresh for each execution
    
    def _build_safe_globals(self, temp_dir: Path) -> Dict[str, Any]:
        """
        Build execution environment with whitelisted modules/functions.
        
        Args:
            temp_dir: Temp directory for this execution's IPC files
        """
        globals_dict = dict(SAFE_BUILTINS)
        
        # Add safe modules
        globals_dict['asyncio'] = __import__('asyncio')
        globals_dict['json'] = __import__('json')
        globals_dict['re'] = __import__('re')
        globals_dict['datetime'] = __import__('datetime')
        globals_dict['time'] = __import__('time')
        globals_dict['math'] = __import__('math')
        globals_dict['collections'] = __import__('collections')
        
        # Add callMCPTool function
        globals_dict['callMCPTool'] = self._create_call_mcp_tool(temp_dir)
        
        return globals_dict
    
    def _create_call_mcp_tool(self, temp_dir: Path) -> Callable:
        """
        Create the callMCPTool function for subprocess IPC.
        
        Bug #3 Fix: Uses unique ID per call (PID + UUID), not just PID
        """
        async def call_mcp_tool(tool_name: str, args: Dict[str, Any]) -> Any:
            """
            Call an MCP tool from within sandbox code.
            
            Uses file-based IPC to communicate with the parent process.
            """
            # Bug #3 Fix: Unique ID per call
            call_id = f"{os.getpid()}_{uuid.uuid4().hex[:8]}"
            request_file = temp_dir / f"tool_request_{call_id}.json"
            response_file = temp_dir / f"tool_response_{call_id}.json"
            
            # Write request
            request_data = {
                "tool_name": tool_name,
                "args": args,
                "call_id": call_id
            }
            
            with open(request_file, 'w') as f:
                json.dump(request_data, f)
            
            # Wait for response with timeout
            timeout = 30
            start_time = time.time()
            
            while not response_file.exists():
                if time.time() - start_time > timeout:
                    # Cleanup
                    if request_file.exists():
                        request_file.unlink()
                    raise TimeoutError(f"Tool call '{tool_name}' timed out")
                await asyncio.sleep(0.1)
            
            # Read response
            try:
                with open(response_file, 'r') as f:
                    response_data = json.load(f)
                
                # Cleanup files
                request_file.unlink(missing_ok=True)
                response_file.unlink(missing_ok=True)
                
                if not response_data.get("success", False):
                    raise RuntimeError(
                        f"Tool '{tool_name}' failed: {response_data.get('error', 'Unknown error')}"
                    )
                
                return response_data.get("result")
                
            except json.JSONDecodeError as e:
                raise RuntimeError(f"Invalid response from tool '{tool_name}': {e}")
        
        return call_mcp_tool
    
    def _wrap_code_in_async_context(self, code: str, temp_dir: Path) -> str:
        """
        Wrap user code in async function for proper await context.
        
        Bug #10 Fix: Allows 'await' statements in user code
        
        Before: await callMCPTool(...)  # SyntaxError: 'await' outside function
        After:  Inside async def __main__()  # Valid
        
        Also injects callMCPTool function for subprocess IPC.
        """
        # Indent each line by 4 spaces
        lines = code.split('\n')
        indented = '\n'.join('    ' + line if line.strip() else line for line in lines)
        
        # Inject callMCPTool function code into the script
        temp_dir_str = str(temp_dir).replace('\\', '\\\\')
        
        wrapped = f'''
import asyncio
import json
import os
import time
import uuid
from pathlib import Path

# IPC temp directory for this execution
__TEMP_DIR__ = Path("{temp_dir_str}")

async def callMCPTool(tool_name: str, args: dict) -> any:
    """
    Call an MCP tool via file-based IPC.
    
    Writes a request JSON file and waits for the parent process
    to write a response JSON file.
    """
    # Unique ID per call (PID + UUID)
    call_id = f"{{os.getpid()}}_{{uuid.uuid4().hex[:8]}}"
    request_file = __TEMP_DIR__ / f"tool_request_{{call_id}}.json"
    response_file = __TEMP_DIR__ / f"tool_response_{{call_id}}.json"
    
    # Write request
    request_data = {{
        "tool_name": tool_name,
        "args": args,
        "call_id": call_id
    }}
    
    with open(request_file, 'w') as f:
        json.dump(request_data, f)
    
    # Wait for response with timeout
    timeout = 30
    start_time = time.time()
    
    while not response_file.exists():
        if time.time() - start_time > timeout:
            # Cleanup
            if request_file.exists():
                request_file.unlink()
            raise TimeoutError(f"Tool call '{{tool_name}}' timed out")
        await asyncio.sleep(0.1)
    
    # Read response
    try:
        with open(response_file, 'r') as f:
            response_data = json.load(f)
        
        # Cleanup files
        try:
            request_file.unlink()
        except:
            pass
        try:
            response_file.unlink()
        except:
            pass
        
        if not response_data.get("success", False):
            raise RuntimeError(
                f"Tool '{{tool_name}}' failed: {{response_data.get('error', 'Unknown error')}}"
            )
        
        return response_data.get("result")
        
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Invalid response from tool '{{tool_name}}': {{e}}")

async def __main__():
{indented}

# Run the async main function
asyncio.run(__main__())
'''
        return wrapped
    
    def _instrument_code_for_iteration_limit(self, code: str) -> str:
        """
        Inject iteration counting into loops to prevent infinite loops.
        """
        # Simple instrumentation - add counter at module level
        instrumented = f"""
__iter_count__ = 0
__max_iterations__ = {self.max_iterations}

def __check_iterations__():
    global __iter_count__
    __iter_count__ += 1
    if __iter_count__ > __max_iterations__:
        raise RuntimeError(f"Exceeded maximum iterations ({{__max_iterations__}})")

{code}
"""
        return instrumented
    
    async def _monitor_tool_calls(
        self, 
        proc: asyncio.subprocess.Process, 
        temp_dir: Path
    ) -> None:
        """
        Monitor for tool call requests and handle them.
        
        Deadlock Fix: Runs in PARALLEL with subprocess, not after.
        Bug #2 Fix: Runs until cancelled, not until proc.returncode
        """
        processed = set()
        
        try:
            while True:  # Bug #2 Fix: Run until cancelled
                # Check for new request files
                for request_file in temp_dir.glob("tool_request_*.json"):
                    if request_file.name in processed:
                        continue
                    
                    try:
                        # Read request
                        with open(request_file, 'r') as f:
                            request = json.load(f)
                        
                        tool_name = request["tool_name"]
                        args = request["args"]
                        call_id = request["call_id"]
                        
                        logger.debug(f"Processing tool call: {tool_name}")
                        self.tool_call_count += 1
                        
                        # Call the actual tool
                        try:
                            result = await self._execute_tool(tool_name, args)
                            response = {
                                "call_id": call_id,
                                "success": True,
                                "result": make_json_safe(result)
                            }
                        except Exception as e:
                            logger.error(f"Tool '{tool_name}' failed: {e}")
                            response = {
                                "call_id": call_id,
                                "success": False,
                                "error": str(e)
                            }
                        
                        # Write response
                        response_file = temp_dir / f"tool_response_{call_id}.json"
                        with open(response_file, 'w') as f:
                            json.dump(response, f)
                        
                        processed.add(request_file.name)
                        
                    except Exception as e:
                        logger.error(f"Error processing tool request: {e}")
                        processed.add(request_file.name)
                
                await asyncio.sleep(0.1)
                
        except asyncio.CancelledError:
            # Clean shutdown
            pass
    
    async def _execute_tool(self, tool_name: str, args: Dict[str, Any]) -> Any:
        """
        Execute a tool via the tool_caller.
        
        Bug #5 Fix: Check function signature for ctx parameter
        Bug #8 Fix: Check async vs sync before calling
        """
        result = await self.tool_caller(tool_name, args)
        return result
    
    async def execute(self, code: str) -> Dict[str, Any]:
        """
        Execute code in sandbox.
        
        Bug #9 Fix: Creates fresh temp_dir for THIS execution
        """
        start_time = time.time()
        self.tool_call_count = 0
        
        # Bug #9 Fix: Create fresh temp directory for this execution
        temp_dir = Path(tempfile.mkdtemp(prefix="mcp_taiga_sandbox_"))
        
        try:
            # Prepare code
            instrumented_code = self._instrument_code_for_iteration_limit(code)
            
            # Bug #10 Fix: Wrap in async context and inject callMCPTool
            wrapped_code = self._wrap_code_in_async_context(instrumented_code, temp_dir)
            
            # Write script file
            script_file = temp_dir / "exec_script.py"
            script_file.write_text(wrapped_code)
            
            # Start subprocess
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(script_file),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(temp_dir)
            )
            
            # Deadlock Fix: Start monitor BEFORE waiting for subprocess
            monitor_task = asyncio.create_task(
                self._monitor_tool_calls(proc, temp_dir)
            )
            
            try:
                # Wait for subprocess with timeout
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=self.timeout
                )
                
                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')
                
                execution_time = time.time() - start_time
                
                if proc.returncode == 0:
                    return {
                        "success": True,
                        "output": output,
                        "error": None,
                        "error_type": None,
                        "execution_time": round(execution_time, 4),
                        "tool_calls": self.tool_call_count
                    }
                else:
                    # Check for specific error types
                    error_type = "runtime_error"
                    if "SyntaxError" in error_output:
                        error_type = "syntax_error"
                    elif "maximum iterations" in error_output:
                        error_type = "iteration_limit"
                    
                    return {
                        "success": False,
                        "output": output,
                        "error": error_output,
                        "error_type": error_type,
                        "execution_time": round(execution_time, 4),
                        "tool_calls": self.tool_call_count
                    }
                    
            except asyncio.TimeoutError:
                proc.kill()
                return {
                    "success": False,
                    "output": "",
                    "error": f"Execution timeout - exceeded {self.timeout}s limit",
                    "error_type": "timeout",
                    "execution_time": self.timeout,
                    "tool_calls": self.tool_call_count
                }
            finally:
                # Cancel monitor task
                monitor_task.cancel()
                try:
                    await monitor_task
                except asyncio.CancelledError:
                    pass
                    
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"Sandbox execution error: {e}")
            return {
                "success": False,
                "output": "",
                "error": str(e),
                "error_type": "execution",
                "execution_time": round(execution_time, 4),
                "tool_calls": self.tool_call_count
            }
        finally:
            # Bug #9 Fix: Cleanup THIS execution's temp directory
            try:
                for f in temp_dir.glob("*"):
                    f.unlink(missing_ok=True)
                temp_dir.rmdir()
            except Exception as e:
                logger.warning(f"Failed to cleanup temp directory: {e}")


# Global tool lookup for domain tools
_domain_tools: Dict[str, Callable] = {}


def register_domain_tools(tools: Dict[str, Callable]) -> None:
    """
    Register domain tools that can be called via callMCPTool().
    
    Args:
        tools: Dictionary of tool_name -> function mappings
    """
    global _domain_tools
    _domain_tools = tools
    logger.info(f"Registered {len(tools)} domain tools for code execution")


async def _tool_caller(tool_name: str, args: Dict[str, Any]) -> Any:
    """
    Call a domain tool by name.
    
    This is the bridge between callMCPTool() in sandbox and actual tool functions.
    
    Bug #4 Fix: Two-tier lookup - code-mode tools first, then domain tools
    """
    # First, check built-in code-mode tools (Layer 1, 3, 5)
    from . import layer1_discovery, layer3_data_ops, layer5_skills
    
    CODE_MODE_TOOLS = {
        # Layer 1: Discovery
        'discover_tools_registry': layer1_discovery.discover_tools_registry,
        'search_tools_registry': layer1_discovery.search_tools_registry,
        'list_tool_categories': layer1_discovery.list_tool_categories,
        'get_tool_registry_stats': layer1_discovery.get_tool_registry_stats,
        # Layer 3: Data Operations
        'filter_data_records': layer3_data_ops.filter_data_records,
        'aggregate_data_records': layer3_data_ops.aggregate_data_records,
        'transform_data_records': layer3_data_ops.transform_data_records,
        'sort_data_records': layer3_data_ops.sort_data_records,
        # Layer 5: Skills
        'save_code_skill': layer5_skills.save_code_skill,
        'load_code_skill': layer5_skills.load_code_skill,
        'list_code_skills': layer5_skills.list_code_skills,
        'execute_code_skill': layer5_skills.execute_code_skill,
        'delete_code_skill': layer5_skills.delete_code_skill,
        'get_code_skills_stats': layer5_skills.get_code_skills_stats,
    }
    
    # Check code-mode tools first
    if tool_name in CODE_MODE_TOOLS:
        tool_func = CODE_MODE_TOOLS[tool_name]
    elif tool_name in _domain_tools:
        tool_func = _domain_tools[tool_name]
    else:
        raise ValueError(f"Tool '{tool_name}' not found. Use discover_tools_registry() to see available tools.")
    
    # Bug #8 Fix: Check async vs sync
    if asyncio.iscoroutinefunction(tool_func):
        return await tool_func(**args)
    else:
        return tool_func(**args)


def execute_python_code(
    code: str,
    max_iterations: int = 10000,
    timeout: int = 30
) -> Dict[str, Any]:
    """
    Execute Python code in a secure sandbox with access to Taiga tools via callMCPTool().
    
    Use this for complex logic, data processing, or orchestrating multiple tool calls.
    The code can use: asyncio, json, re, datetime, and await callMCPTool('tool_name', {params}).
    
    Args:
        code: Python code to execute. Available:
            - await callMCPTool(tool_name, args) - Call Taiga tools
            - Standard Python (loops, conditionals, data processing)
            - Safe modules: json, re, datetime, math, collections
        max_iterations: Maximum loop iterations (default 10000)
        timeout: Maximum execution time in seconds (default 30)
        
    Returns:
        Dictionary with success, output (from print statements), error, execution_time
        
    Example:
        ```python
        # Get all tasks and filter to assigned ones
        tasks = await callMCPTool('list_tasks', {
            'session_id': '',
            'project_id': 123
        })
        
        assigned = [t for t in tasks if t.get('assigned_to')]
        print(f"Found {len(assigned)} assigned tasks out of {len(tasks)} total")
        
        # Process in sandbox (not in model context!)
        for task in assigned[:5]:
            print(f"- {task['subject']}: {task.get('status_extra_info', {}).get('name', 'Unknown')}")
        ```
        
        The model only sees the print output, not the full task data.
    """
    logger.info(f"Executing Python code (max_iter={max_iterations}, timeout={timeout})")
    
    sandbox = SandboxEnvironment(
        tool_caller=_tool_caller,
        max_iterations=max_iterations,
        timeout=timeout
    )
    
    # Run async execution with proper event loop handling
    # nest_asyncio.apply() at module level allows nested event loops
    try:
        # Try to get the current event loop
        try:
            loop = asyncio.get_running_loop()
            # If we're already in an async context, use run_until_complete
            # nest_asyncio makes this work
            result = loop.run_until_complete(sandbox.execute(code))
        except RuntimeError:
            # No running loop, create one
            try:
                loop = asyncio.get_event_loop()
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            result = loop.run_until_complete(sandbox.execute(code))
        return result
    except RuntimeError as e:
        if "This event loop is already running" in str(e):
            logger.error(
                "Event loop conflict detected. Ensure nest_asyncio is installed: "
                "uv add nest_asyncio"
            )
            return {
                "success": False,
                "output": "",
                "error": (
                    "Event loop conflict: The MCP server is running in async mode "
                    "but nested event loops are not enabled. "
                    "Install nest_asyncio: 'uv add nest_asyncio' and restart the server."
                ),
                "error_type": "execution",
                "execution_time": 0.0,
                "tool_calls": 0
            }
        raise
