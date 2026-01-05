# resilience.py
"""
Resilience utilities for Taiga MCP server.
Provides retry decorators, error types, and session management helpers.
"""
import os
import time
import logging
from typing import Optional, Dict, Any, Callable, TypeVar, ParamSpec, NamedTuple
from functools import wraps
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
    RetryError
)

logger = logging.getLogger(__name__)


# --- Configuration ---
@dataclass
class ResilienceConfig:
    """Configuration for resilience features."""
    max_retries: int = int(os.getenv("TAIGA_MAX_RETRIES", "3"))
    retry_delay: float = float(os.getenv("TAIGA_RETRY_DELAY", "1.0"))
    session_refresh_interval: int = int(os.getenv("TAIGA_SESSION_REFRESH_INTERVAL", "3600"))
    
    def __post_init__(self):
        # Ensure valid values
        self.max_retries = max(1, self.max_retries)
        self.retry_delay = max(0.1, self.retry_delay)
        self.session_refresh_interval = max(60, self.session_refresh_interval)


# Global config instance
config = ResilienceConfig()


# --- Error Types ---
class TaigaErrorCode(Enum):
    """Structured error codes for agent decision-making."""
    AUTH_FAILED = "AUTH_FAILED"  # Credentials wrong, don't retry
    SESSION_EXPIRED = "SESSION_EXPIRED"  # Will auto-recover on next call
    TRANSIENT_ERROR = "TRANSIENT_ERROR"  # Network issue, retry recommended
    API_ERROR = "API_ERROR"  # Taiga server issue
    VALIDATION_ERROR = "VALIDATION_ERROR"  # Invalid parameters
    NOT_FOUND = "NOT_FOUND"  # Resource not found
    PERMISSION_DENIED = "PERMISSION_DENIED"  # User lacks permission
    UNKNOWN = "UNKNOWN"  # Unexpected error


class TaigaError(Exception):
    """
    Structured error for Taiga MCP operations.
    Provides error code, message, and retryability for agents.
    """
    
    def __init__(
        self,
        code: TaigaErrorCode,
        message: str,
        is_retryable: bool = False,
        details: Optional[Dict[str, Any]] = None,
        original_error: Optional[Exception] = None
    ):
        self.code = code
        self.message = message
        self.is_retryable = is_retryable
        self.details = details or {}
        self.original_error = original_error
        super().__init__(message)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for MCP response."""
        return {
            "error": True,
            "code": self.code.value,
            "message": self.message,
            "is_retryable": self.is_retryable,
            "details": self.details
        }
    
    def __str__(self) -> str:
        return f"[{self.code.value}] {self.message} (retryable: {self.is_retryable})"


# --- Error Factory Functions ---
def transient_error(message: str, original: Optional[Exception] = None) -> TaigaError:
    """Create a transient (retryable) error."""
    return TaigaError(
        code=TaigaErrorCode.TRANSIENT_ERROR,
        message=message,
        is_retryable=True,
        original_error=original
    )


def session_expired_error(message: str = "Session expired", original: Optional[Exception] = None) -> TaigaError:
    """Create a session expired error."""
    return TaigaError(
        code=TaigaErrorCode.SESSION_EXPIRED,
        message=message,
        is_retryable=True,
        original_error=original
    )


def auth_failed_error(message: str = "Authentication failed", original: Optional[Exception] = None) -> TaigaError:
    """Create an authentication failed error."""
    return TaigaError(
        code=TaigaErrorCode.AUTH_FAILED,
        message=message,
        is_retryable=False,
        original_error=original
    )


def classify_exception(error: Exception) -> TaigaError:
    """
    Classify a Taiga exception into a structured TaigaError.
    
    Args:
        error: The original exception
    
    Returns:
        A TaigaError with appropriate code and retryability
    """
    error_str = str(error).lower()
    
    # Authentication failures
    if "401" in error_str or "unauthorized" in error_str or "invalid credentials" in error_str:
        return auth_failed_error(f"Authentication failed: {error}", error)
    
    # Session expired
    if "token" in error_str and ("expired" in error_str or "invalid" in error_str):
        return session_expired_error(f"Session expired: {error}", error)
    
    # Not found
    if "404" in error_str or "not found" in error_str:
        return TaigaError(
            code=TaigaErrorCode.NOT_FOUND,
            message=f"Resource not found: {error}",
            is_retryable=False,
            original_error=error
        )
    
    # Permission denied
    if "403" in error_str or "forbidden" in error_str or "permission" in error_str:
        return TaigaError(
            code=TaigaErrorCode.PERMISSION_DENIED,
            message=f"Permission denied: {error}",
            is_retryable=False,
            original_error=error
        )
    
    # Network/transient errors
    if isinstance(error, (ConnectionError, TimeoutError, OSError)):
        return transient_error(f"Network error: {error}", error)
    
    if "timeout" in error_str or "connection" in error_str:
        return transient_error(f"Transient error: {error}", error)
    
    # Server errors (5xx)
    if "500" in error_str or "502" in error_str or "503" in error_str or "504" in error_str:
        return TaigaError(
            code=TaigaErrorCode.API_ERROR,
            message=f"Taiga server error: {error}",
            is_retryable=True,
            original_error=error
        )
    
    # Validation errors
    if "validation" in error_str or "required" in error_str:
        return TaigaError(
            code=TaigaErrorCode.VALIDATION_ERROR,
            message=f"Validation error: {error}",
            is_retryable=False,
            original_error=error
        )
    
    # Default to API error
    return TaigaError(
        code=TaigaErrorCode.API_ERROR,
        message=f"Taiga API error: {error}",
        is_retryable=False,
        original_error=error
    )


# --- Session State Tracking ---
@dataclass
class SessionState:
    """
    Tracks session state and freshness for proactive refresh.
    """
    _last_auth_time: Optional[float] = None
    _last_auth_session_id: Optional[str] = None
    _last_successful_call: Optional[float] = None
    _failure_count: int = 0
    _consecutive_failures: int = 0
    
    def record_auth(self, session_id: str):
        """Record successful authentication."""
        self._last_auth_time = time.time()
        self._last_auth_session_id = session_id
        self._consecutive_failures = 0
        logger.debug(f"Auth success recorded for session {session_id[:8]}...")
    
    def record_call_success(self):
        """Record successful API call."""
        self._last_successful_call = time.time()
        self._consecutive_failures = 0
    
    def record_failure(self):
        """Record a failure."""
        self._failure_count += 1
        self._consecutive_failures += 1
        logger.warning(f"Failure recorded. Consecutive: {self._consecutive_failures}, Total: {self._failure_count}")
    
    def is_session_fresh(self, refresh_interval: Optional[int] = None) -> bool:
        """Check if session is still considered fresh (not due for refresh)."""
        if self._last_auth_time is None:
            return False
        
        interval = refresh_interval if refresh_interval is not None else config.session_refresh_interval
        age = time.time() - self._last_auth_time
        is_fresh = age < interval
        
        if not is_fresh:
            logger.info(f"Session age ({age:.0f}s) exceeds refresh interval ({interval}s)")
        
        return is_fresh
    
    def should_proactive_refresh(self) -> bool:
        """Check if we should proactively refresh (80% of interval elapsed)."""
        if self._last_auth_time is None:
            return True
        
        age = time.time() - self._last_auth_time
        threshold = config.session_refresh_interval * 0.8
        return age > threshold
    
    def get_status(self) -> Dict[str, Any]:
        """Get current session tracking status."""
        now = time.time()
        return {
            "last_auth_time": self._last_auth_time,
            "last_auth_age_seconds": round(now - self._last_auth_time, 1) if self._last_auth_time else None,
            "last_auth_session_id": self._last_auth_session_id[:8] + "..." if self._last_auth_session_id else None,
            "last_successful_call": self._last_successful_call,
            "last_call_age_seconds": round(now - self._last_successful_call, 1) if self._last_successful_call else None,
            "failure_count": self._failure_count,
            "consecutive_failures": self._consecutive_failures,
            "is_fresh": self.is_session_fresh(),
            "needs_refresh": self.should_proactive_refresh()
        }
    
    def to_dict(self) -> Dict[str, Any]:
        """Alias for get_status() for compatibility."""
        return self.get_status()
    
    @property
    def consecutive_failures(self) -> int:
        """Property accessor for consecutive failures count."""
        return self._consecutive_failures
    
    @property
    def failure_count(self) -> int:
        """Property accessor for total failure count."""
        return self._failure_count
    
    def reset(self):
        """Reset all tracking state."""
        self._last_auth_time = None
        self._last_auth_session_id = None
        self._last_successful_call = None
        self._failure_count = 0
        self._consecutive_failures = 0


# Global session state instance
session_state = SessionState()


# --- Health Check Types ---
class ConnectionStatus(Enum):
    """Connection status for health checks."""
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    DEGRADED = "degraded"
    UNKNOWN = "unknown"


@dataclass
class HealthCheckResult:
    """Result of a health check operation."""
    status: ConnectionStatus
    is_authenticated: bool
    session_valid: bool
    latency_ms: Optional[float] = None
    error_message: Optional[str] = None
    taiga_host: Optional[str] = None
    username: Optional[str] = None
    session_age_seconds: Optional[float] = None
    consecutive_failures: int = 0
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for MCP response."""
        return {
            "status": self.status.value,
            "is_authenticated": self.is_authenticated,
            "session_valid": self.session_valid,
            "latency_ms": self.latency_ms,
            "error_message": self.error_message,
            "taiga_host": self.taiga_host,
            "username": self.username,
            "session_age_seconds": self.session_age_seconds,
            "consecutive_failures": self.consecutive_failures,
            "timestamp": self.timestamp,
            "is_healthy": self.status == ConnectionStatus.CONNECTED and self.session_valid
        }


# --- Retry Decorators ---
P = ParamSpec('P')
T = TypeVar('T')


def create_retry_decorator(
    max_attempts: int = None,
    min_wait: float = None,
    max_wait: float = 10.0,
    retryable_exceptions: tuple = (ConnectionError, TimeoutError, OSError)
):
    """
    Create a tenacity retry decorator with configurable settings.
    """
    max_attempts = max_attempts or config.max_retries
    min_wait = min_wait or config.retry_delay
    
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=min_wait, min=min_wait, max=max_wait),
        retry=retry_if_exception_type(retryable_exceptions),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True
    )


# Pre-configured retry decorator for auth operations
auth_retry = create_retry_decorator(
    max_attempts=config.max_retries,
    min_wait=config.retry_delay,
    max_wait=10.0,
    retryable_exceptions=(ConnectionError, TimeoutError, OSError)
)

# Pre-configured retry decorator for API operations
api_retry = create_retry_decorator(
    max_attempts=2,
    min_wait=0.5,
    max_wait=5.0,
    retryable_exceptions=(ConnectionError, TimeoutError)
)


def wrap_tool_with_resilience(func: Callable[P, T]) -> Callable[P, T]:
    """
    Decorator that wraps a tool function with resilience features.
    """
    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            result = func(*args, **kwargs)
            session_state.record_call_success()
            return result
        except Exception as e:
            session_state.record_failure()
            mcp_error = classify_exception(e)
            logger.error(f"Tool {func.__name__} failed: {mcp_error}")
            raise mcp_error
    
    return wrapper
