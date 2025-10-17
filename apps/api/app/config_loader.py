from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
DEFAULT_CONFIG_NAME = "default.yaml"
LOCAL_CONFIG_NAME = "local.yaml"


def _load_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _merge_dicts(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_dicts(result[key], value)
        else:
            result[key] = value
    return result


def _coerce_dataclass(cls, raw: Optional[Dict[str, Any]]):
    raw = raw or {}
    valid = {f.name for f in fields(cls)}
    filtered = {k: raw[k] for k in raw if k in valid}
    return cls(**filtered)


@dataclass
class APIConfig:
    port: int = 8000
    log_level: str = "info"


@dataclass
class LLMConfig:
    provider: str = "gemini"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-5-mini"
    openai_max_retries: int = 3
    openai_retry_delay: float = 0.5
    openai_retry_jitter: float = 0.2
    use_responses_api: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    thinking_budget: int = -1
    orchestrator_output_model: str = "gemini-2.5-pro"


@dataclass
class AgentConfig:
    model: str = "gemini-2.5-flash"
    thinking_budget: int = -1


@dataclass
class OrchestratorConfig:
    max_iterations: int = 3
    max_iterations_hard: Optional[int] = None
    completeness_threshold: float = 0.85
    query_dedup_threshold: float = 0.88
    max_parallel_searches: int = 2
    max_queries_per_iteration: int = 4
    max_gap_suggestions: int = 3
    memory_top_k: int = 3
    max_tokens_budget: Optional[int] = None
    max_wallclock_seconds: Optional[float] = None
    alignment_threshold: float = 0.6
    novelty_threshold: float = 0.4


@dataclass
class SearchConfig:
    internet_provider: str = "tavily"
    tavily_api_key: str = ""
    brave_api_key: str = ""


@dataclass
class GraphConfig:
    backend: str = "memory"
    memory_path: str = ""
    strict: bool = False


@dataclass
class Neo4jConfig:
    uri: str = ""
    username: str = "neo4j"
    password: str = "pass"


@dataclass
class EmbeddingsConfig:
    provider: str = "google"
    google_embed_model: str = "text-embedding-005"
    openai_embedding_model: str = "text-embedding-3-large"


@dataclass
class SessionsConfig:
    db_path: str = ""
    ttl_seconds: float = 604800.0


@dataclass
class PolicyConfig:
    block_pattern: str = r"(?i)\b(?:bomb|attack|explosive|malware|weapon|racist|hate)\b"
    max_tokens: int = 1200


@dataclass
class ToolSandboxConfig:
    allowlist: List[str] = field(default_factory=list)
    max_calls_per_session: int = 5


@dataclass
class WebSearchConfig:
    cache_ttl: int = 300
    cache_maxsize: int = 128
    rate_limit: int = 15
    rate_period: int = 60


@dataclass
class ToolsConfig:
    sandbox: ToolSandboxConfig = field(default_factory=ToolSandboxConfig)
    web_search: WebSearchConfig = field(default_factory=WebSearchConfig)


@dataclass
class UIConfig:
    web_port: int = 5173


@dataclass
class AppConfig:
    api: APIConfig
    llm: LLMConfig
    agent: AgentConfig
    orchestrator: OrchestratorConfig
    search: SearchConfig
    graph: GraphConfig
    neo4j: Neo4jConfig
    embeddings: EmbeddingsConfig
    sessions: SessionsConfig
    policy: PolicyConfig
    tools: ToolsConfig
    ui: UIConfig


def load_app_config() -> AppConfig:
    default_path = CONFIG_DIR / DEFAULT_CONFIG_NAME
    local_path = CONFIG_DIR / LOCAL_CONFIG_NAME

    data = _load_yaml(default_path)
    overrides = _load_yaml(local_path)
    if overrides:
        data = _merge_dicts(data, overrides)

    tools_payload = data.get("tools", {}) or {}

    return AppConfig(
        api=_coerce_dataclass(APIConfig, data.get("api")),
        llm=_coerce_dataclass(LLMConfig, data.get("llm")),
        agent=_coerce_dataclass(AgentConfig, data.get("agent")),
        orchestrator=_coerce_dataclass(OrchestratorConfig, data.get("orchestrator")),
        search=_coerce_dataclass(SearchConfig, data.get("search")),
        graph=_coerce_dataclass(GraphConfig, data.get("graph")),
        neo4j=_coerce_dataclass(Neo4jConfig, data.get("neo4j")),
        embeddings=_coerce_dataclass(EmbeddingsConfig, data.get("embeddings")),
        sessions=_coerce_dataclass(SessionsConfig, data.get("sessions")),
        policy=_coerce_dataclass(PolicyConfig, data.get("policy")),
        tools=ToolsConfig(
            sandbox=_coerce_dataclass(ToolSandboxConfig, tools_payload.get("sandbox")),
            web_search=_coerce_dataclass(WebSearchConfig, tools_payload.get("web_search")),
        ),
        ui=_coerce_dataclass(UIConfig, data.get("ui")),
    )


CONFIG = load_app_config()
