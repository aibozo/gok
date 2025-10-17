from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

from ..config_loader import CONFIG


class ToolBlockedError(RuntimeError):
    """Raised when a tool is not permitted by policy."""


class ToolQuotaExceededError(RuntimeError):
    """Raised when a tool exceeds configured invocation quotas."""


_SANDBOX: Optional["ToolSandbox"] = None
_LOCK = threading.Lock()


def get_sandbox() -> "ToolSandbox":
    global _SANDBOX
    with _LOCK:
        if _SANDBOX is None:
            _SANDBOX = ToolSandbox()
        return _SANDBOX


def configure_for_tests(allowlist: Optional[str] = None, max_calls: Optional[int] = None) -> None:
    sandbox = ToolSandbox(allowlist=allowlist, max_calls=max_calls)
    global _SANDBOX
    with _LOCK:
        _SANDBOX = sandbox


@dataclass
class ToolResult:
    name: str
    allowed: bool
    detail: Optional[str] = None


class ToolSandbox:
    def __init__(self, allowlist: Optional[str] = None, max_calls: Optional[int] = None) -> None:
        config_allowlist: Optional[Iterable[str]] = allowlist
        if config_allowlist is None:
            config_allowlist = CONFIG.tools.sandbox.allowlist

        parsed_allowlist = []
        if isinstance(config_allowlist, str):
            tokens = config_allowlist.replace(",", " ").split()
            parsed_allowlist = [token.strip() for token in tokens if token.strip()]
        elif isinstance(config_allowlist, Iterable):
            parsed_allowlist = [
                str(item).strip() for item in config_allowlist if str(item).strip()
            ]

        self.allowlist = set(parsed_allowlist) or None

        max_calls_env = (
            max_calls if max_calls is not None else CONFIG.tools.sandbox.max_calls_per_session
        )
        try:
            self.max_calls = int(max_calls_env) if max_calls_env is not None else 5
        except (TypeError, ValueError):
            self.max_calls = 5

        self._usage: Dict[Tuple[str, str], int] = {}
        self._usage_lock = threading.Lock()

    def execute(
        self,
        *,
        session_id: str,
        tool_name: str,
        func: Callable[..., Any],
        args: Optional[tuple] = None,
        kwargs: Optional[dict] = None,
    ) -> Any:
        args = args or ()
        kwargs = kwargs or {}
        self._check_allowed(tool_name)
        self._check_quota(session_id, tool_name)
        return func(*args, **kwargs)

    def _check_allowed(self, tool_name: str) -> None:
        if self.allowlist is None:
            return
        if tool_name not in self.allowlist:
            raise ToolBlockedError(f"Tool '{tool_name}' is not allowed")

    def _check_quota(self, session_id: str, tool_name: str) -> None:
        if self.max_calls <= 0:
            return
        key = (session_id, tool_name)
        with self._usage_lock:
            current = self._usage.get(key, 0)
            if current >= self.max_calls:
                raise ToolQuotaExceededError(f"Tool '{tool_name}' exceeded quota")
            self._usage[key] = current + 1
