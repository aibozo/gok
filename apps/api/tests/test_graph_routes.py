from fastapi.testclient import TestClient

from app.main import app
from app.services.kg.graph_store import _reset_graph_store_cache_for_tests


def setup_function(_):
    _reset_graph_store_cache_for_tests()


def test_graph_status_endpoint(monkeypatch):
    for key in (
        "GRAPH_BACKEND",
        "NEO4J_URI",
        "NEO4J_USERNAME",
        "NEO4J_PASSWORD",
        "GRAPH_BACKEND_STRICT",
    ):
        monkeypatch.delenv(key, raising=False)
    _reset_graph_store_cache_for_tests()

    client = TestClient(app)
    resp = client.get("/graph/status")

    assert resp.status_code == 200
    data = resp.json()
    assert data["backend"] == "memory"
    assert data["status"] == "ok"


def test_graph_snapshot_endpoint():
    client = TestClient(app)

    seed = {
        "nodes": [
            {"id": "python", "label": "Concept", "properties": {"name": "Python"}},
            {"id": "neo4j", "label": "Concept", "properties": {"name": "Neo4j"}},
        ],
        "edges": [
            {"source": "python", "target": "neo4j", "type": "RELATES_TO", "properties": {}},
        ],
    }

    upsert_resp = client.post("/graph/upsert", json=seed)
    assert upsert_resp.status_code == 200

    snapshot = client.get("/graph/snapshot?limit_nodes=1&limit_edges=1")
    assert snapshot.status_code == 200
    body = snapshot.json()

    assert "nodes" in body and isinstance(body["nodes"], list)
    assert "edges" in body and isinstance(body["edges"], list)
    assert body["counts"]["total_nodes"] == 2
    assert body["counts"]["total_edges"] == 1
    assert body["counts"]["returned_nodes"] == 1
    assert body["counts"]["returned_edges"] == 1
