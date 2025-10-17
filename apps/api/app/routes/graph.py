from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import List, Optional

from ..services.kg.graph_store import get_graph_store, graph_store_status
from ..services.kg.schemas import Node, Edge

router = APIRouter(prefix="/graph")


class UpsertRequest(BaseModel):
    nodes: List[Node] = Field(default_factory=list)
    edges: List[Edge] = Field(default_factory=list)


@router.post("/upsert")
async def upsert(req: UpsertRequest):
    store = get_graph_store()
    for n in req.nodes:
        store.upsert_node(n)
    for e in req.edges:
        store.upsert_edge(e)
    return {"status": "ok", "nodes": len(req.nodes), "edges": len(req.edges)}


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    threshold: float = 0.85
    graph_id: Optional[str] = None


@router.post("/search")
async def search(req: SearchRequest):
    store = get_graph_store()
    results = store.search_similar_nodes(req.query, req.top_k, req.threshold, graph_id=req.graph_id)
    return {"results": results}


@router.get("/snapshot")
async def snapshot(limit_nodes: int = 128, limit_edges: int = 256, graph_id: Optional[str] = None):
    store = get_graph_store()
    return store.snapshot(limit_nodes=limit_nodes, limit_edges=limit_edges, graph_id=graph_id)


@router.get("/status")
async def status():
    return graph_store_status()
