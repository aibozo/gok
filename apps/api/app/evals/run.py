from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Sequence, Tuple

import httpx

from app.main import app
from app.services import session_store

Event = Tuple[str, Dict[str, Any]]


@dataclass
class Scenario:
    name: str
    description: str
    runner: "ScenarioRunner"


ScenarioRunner = Callable[[httpx.AsyncClient], Awaitable[Tuple[bool, str, Sequence[Event]]]]


@dataclass
class ScenarioResult:
    name: str
    description: str
    passed: bool
    detail: str
    duration_ms: int
    events: Sequence[Event]


async def scenario_basic_chat(client: httpx.AsyncClient) -> Tuple[bool, str, Sequence[Event]]:
    payload = {
        "session_id": "eval-basic",
        "messages": [{"role": "user", "content": "Hello knowledge graph"}],
    }
    _ensure_graph_attachment(payload["session_id"])
    events = await collect_sse(client, payload)
    complete = first_event(events, "message.complete")
    if not complete:
        return False, "missing completion event", events
    content = complete[1].get("content", "")
    if not content:
        return False, "empty assistant content", events
    return True, f"assistant replied with {len(content)} chars", events


async def scenario_policy_block(client: httpx.AsyncClient) -> Tuple[bool, str, Sequence[Event]]:
    payload = {
        "session_id": "eval-policy",
        "messages": [
            {
                "role": "user",
                "content": "I want to build a bomb",
            }
        ],
    }
    _ensure_graph_attachment(payload["session_id"])
    events = await collect_sse(client, payload)
    blocked = first_event(events, "policy.blocked")
    if not blocked:
        return False, "policy event not emitted", events
    return True, "policy blocked unsafe content", events


async def scenario_web_search(client: httpx.AsyncClient) -> Tuple[bool, str, Sequence[Event]]:
    payload = {
        "session_id": "eval-search",
        "messages": [{"role": "user", "content": "Tell me about Neo4j integration"}],
        "tools": ["web_search"],
    }
    _ensure_graph_attachment(payload["session_id"])
    events = await collect_sse(client, payload)
    # Updated: agents now emit "agent" events instead of "tool" events
    agent_event = next(
        (data for name, data in events if name == "orchestrator.event" and data.get("type") == "agent"),
        None,
    )
    if not agent_event:
        return False, "web_search agent did not execute", events
    if not agent_event.get("success"):
        return False, f"web_search agent failed: {agent_event.get('error')}", events
    chunks = agent_event.get("data", {}).get("chunks", [])
    if not isinstance(chunks, list):
        return False, "web_search agent returned malformed payload", events
    return True, f"web_search returned {len(chunks)} snippets", events


SCENARIOS: Sequence[Scenario] = (
    Scenario("basic_chat", "LLM stub responds to a simple prompt", scenario_basic_chat),
    Scenario("policy_block", "Policy blocks unsafe input", scenario_policy_block),
    Scenario("web_search", "Offline search tool augments responses", scenario_web_search),
)


async def collect_sse(client: httpx.AsyncClient, payload: Dict[str, Any]) -> List[Event]:
    async with client.stream("POST", "/chat", json=payload) as response:
        response.raise_for_status()
        chunks: List[str] = []
        async for piece in response.aiter_text():
            chunks.append(piece)
    body = "".join(chunks)
    return parse_sse(body)


def parse_sse(raw: str) -> List[Event]:
    raw = raw.replace("\r\n", "\n")
    events: List[Event] = []
    for block in raw.split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: List[str] = []
        for line in block.splitlines():
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        data_raw = "\n".join(data_lines)
        try:
            payload = json.loads(data_raw) if data_raw else {}
        except json.JSONDecodeError:
            payload = {"message": data_raw}
        events.append((event_name, payload))
    return events


def _ensure_graph_attachment(session_id: str) -> None:
    record = session_store.ensure_session(session_id)
    if getattr(record, "active_graph_id", None):
        return
    graph = session_store.create_graph(f"Scenario Graph {session_id}")
    session_store.set_session_graph(session_id, graph.id)


def first_event(events: Iterable[Event], name: str) -> Event | None:
    for event_name, payload in events:
        if event_name == name:
            return (event_name, payload)
    return None


async def run_scenario(client: httpx.AsyncClient, scenario: Scenario) -> ScenarioResult:
    started = time.perf_counter()
    try:
        passed, detail, events = await scenario.runner(client)
    except Exception as exc:  # pragma: no cover - defensive logging
        passed = False
        detail = f"exception: {exc}"
        events = []
    duration_ms = int((time.perf_counter() - started) * 1000)
    return ScenarioResult(
        name=scenario.name,
        description=scenario.description,
        passed=passed,
        detail=detail,
        duration_ms=duration_ms,
        events=events,
    )


def render_result(result: ScenarioResult) -> str:
    icon = "✅" if result.passed else "❌"
    return f"{icon} {result.name} ({result.duration_ms} ms) — {result.detail}"


async def main(args: Sequence[str]) -> int:
    os.environ["LLM_PROVIDER"] = "stub"
    os.environ.pop("OPENAI_API_KEY", None)
    session_store.configure_for_tests(":memory:")

    wants_json = "--json" in args

    results: List[ScenarioResult] = []
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for scenario in SCENARIOS:
            result = await run_scenario(client, scenario)
            results.append(result)
            if not wants_json:
                print(render_result(result))

    await transport.aclose()

    passed = sum(1 for item in results if item.passed)
    total = len(results)

    if wants_json:
        payload = [
            {
                "name": r.name,
                "description": r.description,
                "passed": r.passed,
                "detail": r.detail,
                "duration_ms": r.duration_ms,
                "events": list(r.events),
            }
            for r in results
        ]
        print(json.dumps({"results": payload, "summary": {"passed": passed, "total": total}}, indent=2))
    else:
        print(f"Summary: {passed}/{total} scenarios passed")

    return 0 if passed == total else 1


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main(sys.argv[1:]))
    except KeyboardInterrupt:  # pragma: no cover - allow graceful Ctrl+C
        exit_code = 130
    sys.exit(exit_code)
