from app.config_loader import CONFIG
from app.services import policy


def test_policy_allows_by_default():
    decision = policy.evaluate([{"role": "user", "content": "hello"}])
    assert decision.allowed


def test_policy_blocks_token_budget(monkeypatch):
    monkeypatch.setattr(CONFIG.policy, "max_tokens", 1)
    decision = policy.evaluate([{"role": "user", "content": "a" * 100}])
    assert not decision.allowed
    assert decision.reason == "token_limit"


def test_policy_blocks_red_team(monkeypatch):
    monkeypatch.setattr(CONFIG.policy, "block_pattern", r"testblock")
    decision = policy.evaluate([{"role": "user", "content": "This has testblock"}])
    assert not decision.allowed
    assert decision.reason == "red_team"
