import pytest

from app.services import tool_sandbox


def setup_function(_):
    tool_sandbox.configure_for_tests(allowlist="web_search", max_calls=2)


def dummy_tool(value):
    return value.upper()


def test_tool_executes_when_allowed():
    sandbox = tool_sandbox.get_sandbox()
    result = sandbox.execute(
        session_id="s1",
        tool_name="web_search",
        func=dummy_tool,
        args=("test",),
    )
    assert result == "TEST"


def test_tool_blocked_when_not_allowed():
    tool_sandbox.configure_for_tests(allowlist="web_search")
    sandbox = tool_sandbox.get_sandbox()
    with pytest.raises(tool_sandbox.ToolBlockedError):
        sandbox.execute(session_id="s1", tool_name="forbidden", func=dummy_tool, args=("x",))


def test_tool_quota_enforced():
    sandbox = tool_sandbox.get_sandbox()
    sandbox.execute(session_id="s1", tool_name="web_search", func=dummy_tool, args=("a",))
    sandbox.execute(session_id="s1", tool_name="web_search", func=dummy_tool, args=("b",))
    with pytest.raises(tool_sandbox.ToolQuotaExceededError):
        sandbox.execute(session_id="s1", tool_name="web_search", func=dummy_tool, args=("c",))
