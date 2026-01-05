# taiga_client.py
"""
Taiga API client wrapper with session validation and resilience support.
"""
from typing import Optional
import logging
import time

from pytaigaclient import TaigaClient
from pytaigaclient.exceptions import TaigaException

# Ensure logger is named correctly for hierarchy
logger = logging.getLogger(__name__)


class TaigaClientWrapper:
    """
    A wrapper around the pytaiga-client library to manage API instance
    and authentication state with enhanced resilience features.
    """

    def __init__(self, host: str):
        if not host:
            raise ValueError("Taiga host URL cannot be empty.")
        # Store host, but initialize client later during login/token auth
        self.host = self._normalize_host(host)
        # Use the new client type
        self.api: Optional[TaigaClient] = None
        self._username: Optional[str] = None
        self._password: Optional[str] = None
        logger.info(f"TaigaClientWrapper initialized for host: {self.host}")

    @staticmethod
    def _normalize_host(host: str) -> str:
        """Normalize the host URL by removing trailing slashes and /api/v1 suffix."""
        host = host.rstrip('/')
        if host.endswith('/api/v1'):
            host = host[:-7]
        if host.endswith('/api'):
            host = host[:-4]
        return host

    def login(self, username: str, password: str) -> bool:
        """
        Authenticates with the Taiga instance using username and password.
        Stores credentials for potential re-authentication.
        
        Args:
            username: Taiga username
            password: Taiga password
            
        Returns:
            True if login successful
            
        Raises:
            TaigaException: If login fails
        """
        try:
            logger.info(f"Attempting login for user '{username}' on {self.host}")
            # Initialize the client here
            api_instance = TaigaClient(host=self.host)
            # Use the auth resource's login method
            api_instance.auth.login(username=username, password=password)
            self.api = api_instance
            # Store credentials for re-authentication
            self._username = username
            self._password = password
            logger.info(f"Login successful for user '{username}'. Auth token acquired.")
            return True
        except TaigaException as e:
            logger.error(f"Taiga login failed for user '{username}': {e}", exc_info=False)
            self.api = None
            raise e
        except Exception as e:
            logger.error(
                f"An unexpected error occurred during login for user '{username}': {e}", 
                exc_info=True
            )
            self.api = None
            raise TaigaException(f"Unexpected login error: {e}")

    def relogin(self) -> bool:
        """
        Re-authenticate using stored credentials.
        
        Returns:
            True if re-login successful, False if no stored credentials
            
        Raises:
            TaigaException: If login fails
        """
        if not self._username or not self._password:
            logger.warning("Cannot re-login: no stored credentials")
            return False
        
        logger.info(f"Attempting re-login for user '{self._username}'")
        return self.login(self._username, self._password)

    @property
    def is_authenticated(self) -> bool:
        """Checks if the client is currently authenticated (has an API instance with a token)."""
        return self.api is not None and self.api.auth_token is not None

    @property
    def has_stored_credentials(self) -> bool:
        """Check if credentials are stored for re-authentication."""
        return self._username is not None and self._password is not None

    def validate_session(self) -> bool:
        """
        Tests if the current session is still valid by calling users.get_me().
        
        Returns:
            True if session is valid, False otherwise
        """
        if not self.is_authenticated:
            return False
        try:
            self.api.users.get_me()
            return True
        except TaigaException as e:
            logger.warning(f"Session validation failed: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error during session validation: {e}")
            return False

    def test_connection(self) -> tuple:
        """
        Test the connection to the Taiga server.
        
        Returns:
            Tuple of (is_reachable: bool, latency_ms: float, error_message: Optional[str])
        """
        start = time.perf_counter()
        try:
            if not self.is_authenticated:
                # Can't test without auth, but we can try to validate host
                return False, 0.0, "Not authenticated"
            
            # Try a simple API call
            self.api.users.get_me()
            latency = (time.perf_counter() - start) * 1000
            return True, latency, None
        except TaigaException as e:
            latency = (time.perf_counter() - start) * 1000
            return False, latency, str(e)
        except Exception as e:
            latency = (time.perf_counter() - start) * 1000
            return False, latency, f"Connection error: {e}"

    def _ensure_authenticated(self):
        """Internal helper to check authentication before API calls."""
        if not self.is_authenticated:
            logger.error("Action required authentication, but client is not logged in.")
            raise PermissionError("Client not authenticated. Please login first.")

    def get_connection_info(self) -> dict:
        """
        Get information about the current connection state.
        
        Returns:
            Dictionary with connection details
        """
        return {
            "host": self.host,
            "is_authenticated": self.is_authenticated,
            "has_stored_credentials": self.has_stored_credentials,
            "username": self._username if self._username else None
        }
