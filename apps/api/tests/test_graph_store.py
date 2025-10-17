import sys
import types

import pytest

from app.services.kg.graph_store import (
    GraphStoreConfig,
    Neo4jGraphStore,
    _reset_graph_store_cache_for_tests,
    get_graph_store,
    graph_store_status,
)
from app.services.kg.memory_store import MemoryGraphStore
from app.services.kg.schemas import Edge, Node


@pytest.fixture(autouse=True)
def reset_store(monkeypatch):
    _reset_graph_store_cache_for_tests()
    yield
    _reset_graph_store_cache_for_tests()
    sys.modules.pop("neo4j", None)


def test_default_backend_is_memory():
    store = get_graph_store(GraphStoreConfig(backend="memory"))
    assert isinstance(store, MemoryGraphStore)


def test_memory_backend_forced_via_toggle(monkeypatch):
    config = GraphStoreConfig(backend="memory", neo4j_uri="bolt://ignored")
    store = get_graph_store(config)
    assert isinstance(store, MemoryGraphStore)


def test_neo4j_backend_selected_when_available(monkeypatch):
    created_drivers = []

    class DummySession:
        def __init__(self, driver_runs):
            self._driver_runs = driver_runs

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, statement, **params):
            self._driver_runs.append((statement, params))

    class DummyDriver:
        def __init__(self, uri, auth):
            self.uri = uri
            self.auth = auth
            self.runs = []

        def session(self):
            return DummySession(self.runs)

    class DummyGraphDatabase:
        def driver(self, uri, auth=None):
            driver = DummyDriver(uri, auth)
            created_drivers.append(driver)
            return driver

    dummy_module = types.SimpleNamespace(GraphDatabase=DummyGraphDatabase())
    sys.modules["neo4j"] = dummy_module

    config = GraphStoreConfig(
        backend="neo4j",
        neo4j_uri="bolt://dummy",
        neo4j_username="user",
        neo4j_password="pwd",
        allow_memory_fallback=False,
    )

    store = get_graph_store(config)
    assert isinstance(store, Neo4jGraphStore)
    driver = created_drivers[0]
    assert driver.uri == "bolt://dummy"
    assert driver.auth == ("user", "pwd")

    node = Node(id="n1", label="Person", properties={"name": "Ada"})
    store.upsert_node(node)

    edge = Edge(source="n1", target="n2", type="KNOWS", properties={"since": "2024"})
    store.upsert_edge(edge)

    assert len(driver.runs) == 2
    statements = [stmt for stmt, _ in driver.runs]
    assert any("MERGE (n:`Person`" in stmt for stmt in statements)
    assert any("MERGE (a {id:$src})" in stmt for stmt in statements)


def test_neo4j_backend_falls_back_on_error(monkeypatch):
    class FailingGraphDatabase:
        def driver(self, *_, **__):
            raise RuntimeError("boom")

    sys.modules["neo4j"] = types.SimpleNamespace(GraphDatabase=FailingGraphDatabase())
    config = GraphStoreConfig(
        backend="neo4j",
        neo4j_uri="bolt://fails",
        allow_memory_fallback=True,
    )

    store = get_graph_store(config)
    assert isinstance(store, MemoryGraphStore)


def test_graph_store_status_memory(monkeypatch):
    _reset_graph_store_cache_for_tests()
    config = GraphStoreConfig(backend="memory")
    get_graph_store(config)

    status = graph_store_status()
    assert status["backend"] == "memory"
    assert status["status"] == "ok"
    assert status["configured_backend"] in {"auto", "memory"}


def test_graph_store_status_degraded(monkeypatch):
    _reset_graph_store_cache_for_tests()
    config = GraphStoreConfig(
        backend="neo4j",
        neo4j_uri="bolt://example.com:7687",
        neo4j_username="neo4j",
        neo4j_password="pass",
        allow_memory_fallback=True,
    )

    # simulate missing driver module to force fallback without network activity
    def fake_import(name):
        if name == "neo4j":
            raise ModuleNotFoundError("neo4j not installed")
        return original_import(name)

    import importlib

    original_import = importlib.import_module
    monkeypatch.setattr(importlib, "import_module", fake_import)

    _reset_graph_store_cache_for_tests()
    store = get_graph_store(config)
    monkeypatch.setattr("app.services.kg.graph_store._STORE_CACHE", store)
    monkeypatch.setattr("app.services.kg.graph_store._LATEST_CONFIG", config)

    status = graph_store_status()
    assert status["backend"] == "memory"
    assert status["status"] == "degraded"
    assert status["config"]["backend"] == "neo4j"
    assert "fallback" in " ".join(status["details"]).lower()
