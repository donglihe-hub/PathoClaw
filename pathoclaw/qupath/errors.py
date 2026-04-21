from __future__ import annotations


class PathClawError(RuntimeError):
    """Base exception for PathClaw failures."""


class ConfigurationError(PathClawError):
    """Raised when the local environment is not configured correctly."""


class BridgeBuildError(PathClawError):
    """Raised when the QuPath bridge jar cannot be built."""


class QuPathLaunchError(PathClawError):
    """Raised when QuPath cannot be started or stopped cleanly."""


class SessionTimeoutError(PathClawError):
    """Raised when the QuPath bridge does not publish a session in time."""


class BridgeResponseError(PathClawError):
    """Raised when the bridge returns an error payload or invalid response."""

    def __init__(self, action: str, response: dict, status_code: int | None = None) -> None:
        self.action = action
        self.response = response
        self.status_code = status_code
        message = response.get("message") or f"Bridge call failed for {action}"
        error_code = response.get("error_code")
        if error_code:
            message = f"{error_code}: {message}"
        if status_code is not None:
            message = f"HTTP {status_code}: {message}"
        super().__init__(message)
