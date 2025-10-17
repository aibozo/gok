import pytest

from app.services.kg.graph_store import (
    GraphStoreConfig,
    Neo4jGraphStore,
    _reset_graph_store_cache_for_tests,
    get_graph_store,
)
from app.services.kg.schemas import Edge, Node
from app.config_loader import CONFIG


pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def neo4j_test_env():
    neo4j = pytest.importorskip("neo4j")
    try:
        from neo4j.exceptions import Neo4jError, ServiceUnavailable
    except Exception:  # pragma: no cover - fallback for older drivers
        Neo4jError = Exception
        ServiceUnavailable = Exception

    uri = (CONFIG.neo4j.uri or "").strip()
    if not uri:
        pytest.skip("Configure neo4j.uri in config/local.yaml to run Neo4j integration tests")

    username = CONFIG.neo4j.username or "neo4j"
    password = CONFIG.neo4j.password or "pass"

    driver = neo4j.GraphDatabase.driver(uri, auth=(username, password))
    try:
        driver.verify_connectivity()
    except (Neo4jError, ServiceUnavailable, OSError, ConnectionError) as exc:
        driver.close()
        pytest.skip(f"Neo4j connectivity check failed: {exc}")

    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")

    yield {"uri": uri, "username": username, "password": password, "driver": driver}

    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
    driver.close()


@pytest.fixture
def neo4j_store(neo4j_test_env):
    env = neo4j_test_env
    _reset_graph_store_cache_for_tests()

    strict_mode = CONFIG.graph.strict
    config = GraphStoreConfig(
        backend="neo4j",
        neo4j_uri=env["uri"],
        neo4j_username=env["username"],
        neo4j_password=env["password"],
        allow_memory_fallback=not strict_mode,
        memory_path=CONFIG.graph.memory_path,
    )

    store = get_graph_store(config=config)
    if not isinstance(store, Neo4jGraphStore):  # pragma: no cover - defensive
        pytest.skip("Neo4j backend unavailable in strict mode")

    yield store, env["driver"]

    _reset_graph_store_cache_for_tests()


def test_neo4j_store_upsert_and_search(neo4j_store):
    store, driver = neo4j_store

    alpha = Node(id="alpha", label="Concept", properties={"name": "Graph Theory"})
    beta = Node(id="beta", label="Concept", properties={"name": "Network Science"})

    store.upsert_node(alpha)
    store.upsert_node(beta)
    store.upsert_edge(Edge(source="alpha", target="beta", type="RELATED_TO", properties={"weight": 0.42}))

    with driver.session() as session:
        record = session.run(
            "MATCH (a:Concept {id:$src})-[r:RELATED_TO]->(b {id:$dst}) RETURN r, a, b",
            src="alpha",
            dst="beta",
        ).single()
        assert record is not None
        assert record["r"]["weight"] == 0.42

    results = store.search_similar_nodes("Graph")
    ids = [item["id"] for item in results]
    assert "alpha" in ids
