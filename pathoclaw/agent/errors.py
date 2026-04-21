from __future__ import annotations

from pathoclaw.qupath.errors import PathClawError


class AgentError(PathClawError):
    """Base error for the viewer-only agent runtime."""


class ModelClientError(AgentError):
    """Raised when the OpenAI-compatible model endpoint fails."""


class ToolExecutionError(AgentError):
    """Raised when a model tool call is invalid or cannot be executed."""


class FinalAnswerError(AgentError):
    """Raised when the model does not produce a valid final answer."""


class MaxStepsExceededError(AgentError):
    """Raised when the agent loop exceeds the maximum number of steps."""


class MaxToolCallsExceededError(AgentError):
    """Raised when the agent loop exceeds the maximum number of tool calls."""
