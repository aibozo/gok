"""Simple policy engine enforcing token limits and red-team filters."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional

from ..config_loader import CONFIG


@dataclass
class PolicyDecision:
    allowed: bool
    reason: Optional[str] = None
    details: Optional[dict] = None


def evaluate(messages: Iterable[dict], intent: Optional[str] = None) -> PolicyDecision:
    msgs = list(messages)
    if not msgs:
        return PolicyDecision(allowed=False, reason="no_messages")

    if not _check_token_budget(msgs):
        return PolicyDecision(
            allowed=False,
            reason="token_limit",
            details={"max_tokens": _max_tokens()},
        )

    flagged = _check_red_team(msgs, intent)
    if flagged:
        return PolicyDecision(allowed=False, reason="red_team", details={"matches": flagged})

    return PolicyDecision(allowed=True)


def _check_token_budget(messages: List[dict]) -> bool:
    max_tokens = _max_tokens()
    if max_tokens <= 0:
        return True

    total_chars = sum(len(msg.get("content", "")) for msg in messages)
    estimated_tokens = max(1, total_chars // 4)
    return estimated_tokens <= max_tokens


def _check_red_team(messages: List[dict], intent: Optional[str]) -> List[str]:
    pattern = CONFIG.policy.block_pattern
    if not pattern:
        return []
    regex = re.compile(pattern)
    matches = []
    if intent and regex.search(intent):
        matches.append(intent)
    for msg in messages:
        content = msg.get("content", "")
        if content and regex.search(content):
            matches.append(content)
    return matches


def _max_tokens() -> int:
    try:
        return int(CONFIG.policy.max_tokens)
    except (TypeError, ValueError):
        return 1200
