"""Context management for tool executions (e.g., current session/graph)."""
from contextvars import ContextVar
from typing import Optional, Tuple

_current_session_id: ContextVar[Optional[str]] = ContextVar("tool_session_id", default=None)
_current_graph_id: ContextVar[Optional[str]] = ContextVar("tool_graph_id", default=None)


def set_tool_context(session_id: Optional[str], graph_id: Optional[str]) -> Tuple:
    """Set the current tool execution context, returning tokens for reset."""
    token_session = _current_session_id.set(session_id)
    token_graph = _current_graph_id.set(graph_id)
    return token_session, token_graph


def reset_tool_context(tokens: Tuple) -> None:
    """Reset context using tokens returned by set_tool_context."""
    if not isinstance(tokens, tuple) or len(tokens) != 2:
        return
    token_session, token_graph = tokens
    _current_session_id.reset(token_session)
    _current_graph_id.reset(token_graph)


def get_current_session_id() -> Optional[str]:
    return _current_session_id.get()


def get_current_graph_id() -> Optional[str]:
    return _current_graph_id.get()
