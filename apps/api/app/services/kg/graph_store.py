import importlib
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Protocol
from urllib.parse import urlsplit, urlunsplit

from .schemas import Edge, Node
from .memory_store import MemoryGraphStore
from ...config_loader import CONFIG


logger = logging.getLogger(__name__)


class GraphStore(Protocol):
    def upsert_node(self, node: Node): ...

    def upsert_edge(self, edge: Edge): ...

    def search_similar_nodes(
        self,
        query: str,
        top_k: int = 5,
        threshold: float = 0.85,
        graph_id: Optional[str] = None,
    ): ...

    def snapshot(
        self,
        limit_nodes: int = 200,
        limit_edges: int = 400,
        graph_id: Optional[str] = None,
    ): ...


@dataclass(frozen=True)
class GraphStoreConfig:
    """User-facing configuration for the graph store backend."""

    backend: str = "auto"
    neo4j_uri: Optional[str] = None
    neo4j_username: str = "neo4j"
    neo4j_password: str = "pass"
    allow_memory_fallback: bool = True
    memory_path: Optional[str] = None

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "GraphStoreConfig":
        env = env or os.environ
        backend_raw = (env.get("GRAPH_BACKEND") or "auto").strip().lower()
        backend = backend_raw or "auto"
        uri = (env.get("NEO4J_URI") or "").strip() or None
        username = env.get("NEO4J_USERNAME", "neo4j")
        password = env.get("NEO4J_PASSWORD", "pass")
        allow_memory = (env.get("GRAPH_BACKEND_STRICT") or "").strip().lower() not in {
            "1",
            "true",
            "yes",
        }
        memory_path_env = (env.get("GRAPH_MEMORY_PATH") or "").strip()
        if memory_path_env:
            memory_path = os.path.expanduser(memory_path_env)
        else:
            memory_path = str(_DEFAULT_MEMORY_PATH)
        return cls(
            backend=backend,
            neo4j_uri=uri,
            neo4j_username=username,
            neo4j_password=password,
            allow_memory_fallback=allow_memory,
            memory_path=memory_path,
        )

    @classmethod
    def from_app_config(cls, app_config) -> "GraphStoreConfig":
        backend_raw = (getattr(app_config.graph, "backend", "auto") or "auto").strip().lower()
        backend = backend_raw or "auto"
        neo4j_uri = (app_config.neo4j.uri or "").strip() or None
        memory_path_config = (getattr(app_config.graph, "memory_path", "") or "").strip()
        if memory_path_config:
            memory_path = _resolve_memory_path(memory_path_config)
        else:
            memory_path = str(_DEFAULT_MEMORY_PATH)
        allow_memory = not getattr(app_config.graph, "strict", False)
        return cls(
            backend=backend,
            neo4j_uri=neo4j_uri,
            neo4j_username=app_config.neo4j.username,
            neo4j_password=app_config.neo4j.password,
            allow_memory_fallback=allow_memory,
            memory_path=memory_path,
        )


_STORE_CACHE: Optional[GraphStore] = None
_LATEST_CONFIG: Optional[GraphStoreConfig] = None
_MEMORY_STORE_PATH: Optional[str] = None
_DEFAULT_MEMORY_PATH = Path(__file__).resolve().parents[5] / "apps" / "api" / "data" / "kg_memory.json"


def _resolve_memory_path(path_value: str) -> str:
    expanded = Path(os.path.expanduser(path_value))
    if expanded.is_absolute():
        return str(expanded)
    repo_root = Path(__file__).resolve().parents[5]
    return str((repo_root / expanded).resolve())


def get_graph_store(config: Optional[GraphStoreConfig] = None) -> GraphStore:
    """Return a graph store instance based on configuration or environment."""

    global _STORE_CACHE

    global _LATEST_CONFIG

    if config is not None:
        _LATEST_CONFIG = config
        return _create_graph_store(config)

    if _STORE_CACHE is None:
        resolved_config = GraphStoreConfig.from_app_config(CONFIG)
        _LATEST_CONFIG = resolved_config
        _STORE_CACHE = _create_graph_store(resolved_config)
    return _STORE_CACHE


def _create_graph_store(config: GraphStoreConfig) -> GraphStore:
    global _LATEST_CONFIG, _MEMORY_STORE_PATH
    _LATEST_CONFIG = config
    backend = config.backend

    if backend not in {"auto", "memory", "neo4j"}:
        logger.warning("Unknown GRAPH_BACKEND '%s'; defaulting to memory store", backend)
        backend = "memory"

    if backend == "memory" or (backend == "auto" and not config.neo4j_uri):
        _MEMORY_STORE_PATH = config.memory_path
        return MemoryGraphStore(persist_path=config.memory_path)

    # From here on we are expected to use Neo4j.
    try:
        neo4j_module = importlib.import_module("neo4j")
    except Exception as exc:  # pragma: no cover - guarded by tests
        if config.allow_memory_fallback:
            logger.warning("Neo4j backend requested but driver import failed: %s", exc)
            _MEMORY_STORE_PATH = config.memory_path
            return MemoryGraphStore(persist_path=config.memory_path)
        raise RuntimeError("Neo4j backend requested but driver import failed") from exc

    if not config.neo4j_uri:
        if config.allow_memory_fallback:
            logger.warning("Neo4j backend selected without NEO4J_URI; using memory store")
            _MEMORY_STORE_PATH = config.memory_path
            return MemoryGraphStore(persist_path=config.memory_path)
        raise ValueError("NEO4J_URI must be provided when GRAPH_BACKEND=neo4j")

    store: Optional[Neo4jGraphStore] = None
    try:
        store = Neo4jGraphStore(
            neo4j_module, config.neo4j_uri, config.neo4j_username, config.neo4j_password
        )
        store.verify()
        return store
    except Exception as exc:
        if config.allow_memory_fallback:
            logger.warning("Neo4j backend unavailable (%s); falling back to memory", exc)
            if store is not None:
                try:
                    store.close()
                except Exception:  # pragma: no cover - best effort cleanup
                    pass
            _MEMORY_STORE_PATH = config.memory_path
            return MemoryGraphStore(persist_path=config.memory_path)
        raise


def _reset_graph_store_cache_for_tests():  # pragma: no cover - used by tests
    global _STORE_CACHE, _LATEST_CONFIG, _MEMORY_STORE_PATH
    if isinstance(_STORE_CACHE, MemoryGraphStore):
        try:
            _STORE_CACHE.clear()
        except Exception:
            pass
    _STORE_CACHE = None
    _LATEST_CONFIG = None
    if _MEMORY_STORE_PATH:
        try:
            Path(_MEMORY_STORE_PATH).unlink(missing_ok=True)
        except Exception:
            pass
    else:
        default_path = _DEFAULT_MEMORY_PATH
        try:
            default_path.unlink(missing_ok=True)
        except Exception:
            pass
    _MEMORY_STORE_PATH = None


class Neo4jGraphStore:
    """Graph store implementation backed by Neo4j."""

    def __init__(self, neo4j_module, uri: str, user: str, pwd: str):
        self._module = neo4j_module
        self._uri = uri
        self._username = user
        self.driver = self._module.GraphDatabase.driver(uri, auth=(user, pwd))

    def upsert_node(self, node: Node):
        # Escape label with backticks to support spaces (e.g., "Monetary Value")
        graph_key = node.graph_id or "__global__"
        cypher = "MERGE (n:`%s` {id:$id, graph_id:$graph_id}) SET n += $props" % node.label
        props = {**node.properties, "id": node.id, "graph_id": graph_key}
        node.graph_id = node.graph_id or None if graph_key == "__global__" else node.graph_id
        with self.driver.session() as session:
            session.run(cypher, id=node.id, graph_id=graph_key, props=props)

    def upsert_edge(self, edge: Edge):
        graph_key = edge.graph_id or "__global__"
        edge.graph_id = edge.graph_id or None if graph_key == "__global__" else edge.graph_id
        # Escape relationship type with backticks to support spaces
        # For temporal edges (with timestamp), use CREATE to allow multiple instances
        # For non-temporal edges, use MERGE to avoid duplicates
        if "timestamp" in edge.properties:
            # Temporal edge: Create new instance for each timestamp
            cypher = (
                "MERGE (a {id:$src, graph_id:$graph_id})\n"
                "MERGE (b {id:$dst, graph_id:$graph_id})\n"
                f"CREATE (a)-[r:`{edge.type}`]->(b)\n"
                "SET r = $props"
            )
        else:
            # Non-temporal edge: Merge to avoid duplicates
            cypher = (
                "MERGE (a {id:$src, graph_id:$graph_id})\n"
                "MERGE (b {id:$dst, graph_id:$graph_id})\n"
                f"MERGE (a)-[r:`{edge.type}` {{graph_id:$graph_id}}]->(b)\n"
                "SET r += $props"
            )
        with self.driver.session() as session:
            props = {**edge.properties, "graph_id": graph_key}
            session.run(
                cypher,
                src=edge.source,
                dst=edge.target,
                graph_id=graph_key,
                props=props,
            )

    def search_similar_nodes(
        self,
        query: str,
        top_k: int = 5,
        threshold: float = 0.85,
        graph_id: Optional[str] = None,
    ):
        del threshold  # similarity is handled via substring matching for now
        graph_key = graph_id or "__global__"
        cypher = (
            "MATCH (n) "
            "WHERE coalesce(n.graph_id, '__global__') = $graph_id "
            "AND any(val in keys(n) WHERE toString(n[val]) CONTAINS $q) "
            "RETURN n.id as id, coalesce(n.name, n.id) as name LIMIT $k"
        )
        with self.driver.session() as session:
            results = session.run(cypher, q=query, k=top_k, graph_id=graph_key)
            return [
                {
                    "id": record["id"],
                    "name": record["name"],
                    "score": 0.0,
                    "graph_id": None if graph_key == "__global__" else graph_key,
                }
                for record in results
            ]

    def snapshot(
        self,
        limit_nodes: int = 200,
        limit_edges: int = 400,
        graph_id: Optional[str] = None,
    ):
        limit_nodes = max(0, int(limit_nodes)) if isinstance(limit_nodes, int) else 200
        limit_edges = max(0, int(limit_edges)) if isinstance(limit_edges, int) else 400
        graph_key = graph_id or "__global__"

        with self.driver.session() as session:
            node_result = session.run(
                (
                    "MATCH (n) "
                    "WHERE coalesce(n.graph_id, '__global__') = $graph_id "
                    "RETURN coalesce(n.id, elementId(n)) AS id, "
                    "labels(n) AS labels, properties(n) AS props "
                    "LIMIT $limit"
                ),
                limit=limit_nodes,
                graph_id=graph_key,
            )
            edge_result = session.run(
                (
                    "MATCH (a)-[r]->(b) "
                    "WHERE coalesce(a.graph_id, '__global__') = $graph_id "
                    "AND coalesce(b.graph_id, '__global__') = $graph_id "
                    "RETURN coalesce(a.id, elementId(a)) AS source, "
                    "coalesce(b.id, elementId(b)) AS target, "
                    "type(r) AS type, properties(r) AS props "
                    "LIMIT $limit"
                ),
                limit=limit_edges,
                graph_id=graph_key,
            )

            node_rows = list(node_result)
            edge_rows = list(edge_result)

            node_count_rows = session.run(
                "MATCH (n) WHERE coalesce(n.graph_id, '__global__') = $graph_id RETURN count(n) AS total",
                graph_id=graph_key,
            )
            edge_count_rows = session.run(
                "MATCH ()-[r]->() WHERE coalesce(r.graph_id, '__global__') = $graph_id RETURN count(r) AS total",
                graph_id=graph_key,
            )

            total_nodes = next((row["total"] for row in node_count_rows), len(node_rows))
            total_edges = next((row["total"] for row in edge_count_rows), len(edge_rows))

        nodes = []
        for row in node_rows:
            node_id = row.get("id")
            props = row.get("props") or {}
            if not node_id and props:
                node_id = props.get("id")
            if not node_id:
                # Skip nodes without identifiers to keep the client logic simple.
                continue
            labels = row.get("labels")
            label = labels[0] if isinstance(labels, (list, tuple)) and labels else "Concept"
            graph_prop = props.get("graph_id") or (None if graph_key == "__global__" else graph_key)
            nodes.append(
                Node(id=str(node_id), label=label, properties=props, graph_id=graph_prop).model_dump()
            )

        edges = []
        for row in edge_rows:
            source = row.get("source")
            target = row.get("target")
            if not source or not target:
                continue
            edge_type = row.get("type") or "RELATES_TO"
            props = row.get("props") or {}
            graph_prop = props.get("graph_id") or (None if graph_key == "__global__" else graph_key)
            edges.append(
                Edge(
                    source=str(source),
                    target=str(target),
                    type=edge_type,
                    properties=props,
                    graph_id=graph_prop,
                ).model_dump()
            )

        return {
            "generated_at": time.time(),
            "graph_id": None if graph_key == "__global__" else graph_key,
            "nodes": nodes,
            "edges": edges,
            "counts": {
                "total_nodes": int(total_nodes),
                "total_edges": int(total_edges),
                "returned_nodes": len(nodes),
                "returned_edges": len(edges),
            },
        }

    def close(self):  # pragma: no cover - helper for manual shutdown
        self.driver.close()

    def verify(self):  # pragma: no cover - lightweight connectivity probe
        verify = getattr(self.driver, "verify_connectivity", None)
        if callable(verify):
            verify()


def graph_store_status() -> dict:
    """Return diagnostics about the currently active graph store."""

    store = get_graph_store()
    config = _LATEST_CONFIG or GraphStoreConfig.from_env()

    active_backend = "neo4j" if isinstance(store, Neo4jGraphStore) else "memory"
    configured_backend = config.backend if config else "auto"

    status = "ok"
    details = []

    if isinstance(store, Neo4jGraphStore):
        try:
            store.driver.verify_connectivity()
        except Exception as exc:
            status = "error"
            details.append(f"neo4j connectivity failed: {exc}")
    else:
        if config and configured_backend == "neo4j" and config.neo4j_uri:
            if config.allow_memory_fallback:
                status = "degraded"
                details.append("neo4j requested but memory fallback in effect")
            else:  # pragma: no cover - this would have raised earlier
                status = "error"
                details.append("neo4j requested without fallback, configuration invalid")

    config_payload = {}
    if config:
        config_payload = {
            "backend": configured_backend,
            "allow_memory_fallback": config.allow_memory_fallback,
        }
        if config.neo4j_uri:
            config_payload["neo4j_uri"] = _redact_uri(config.neo4j_uri)
            config_payload["neo4j_username"] = config.neo4j_username

    response = {
        "backend": active_backend,
        "configured_backend": configured_backend,
        "status": status,
        "details": details,
        "config": config_payload,
    }

    if isinstance(store, Neo4jGraphStore):
        response["neo4j"] = {
            "uri": _redact_uri(store._uri),
            "username": store._username,
        }

    return response


def _redact_uri(uri: str) -> str:
    """Remove credentials from a URI while keeping host information."""

    try:
        parts = urlsplit(uri)
    except ValueError:  # pragma: no cover - malformed URIs fall back to simple masking
        return uri

    if not parts.netloc:
        return uri

    hostname = parts.hostname or ""
    if parts.port:
        hostname = f"{hostname}:{parts.port}" if hostname else str(parts.port)

    if parts.username or parts.password:
        netloc = hostname
    else:
        netloc = parts.netloc

    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
