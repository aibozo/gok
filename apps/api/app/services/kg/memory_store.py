import json
import os
import time
from collections import defaultdict
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

from .dedup import embed_text
from .schemas import Edge, Node


class MemoryGraphStore:
    def __init__(self, persist_path: Optional[str] = None):
        self._nodes: Dict[str, Dict[str, Node]] = defaultdict(dict)
        self._edges: Dict[str, List[Edge]] = defaultdict(list)
        self._embeds: Dict[str, Dict[str, Any]] = defaultdict(dict)
        self._persist_path = Path(persist_path).resolve() if persist_path else None
        self._lock = Lock()

        if self._persist_path:
            self._load_from_disk()

    @staticmethod
    def _graph_key(graph_id: Optional[str]) -> str:
        return graph_id or "__global__"

    @staticmethod
    def _graph_id_from_key(graph_key: str) -> Optional[str]:
        return None if graph_key == "__global__" else graph_key

    def upsert_node(self, node: Node):
        graph_key = self._graph_key(node.graph_id)
        with self._lock:
            node.graph_id = self._graph_id_from_key(graph_key)
            self._nodes[graph_key][node.id] = node
            name = node.properties.get("name", node.id)
            self._embeds[graph_key][node.id] = embed_text(name)
            self._persist_if_enabled()

    def upsert_edge(self, edge: Edge):
        graph_key = self._graph_key(edge.graph_id)
        with self._lock:
            edge.graph_id = self._graph_id_from_key(graph_key)
            self._edges[graph_key].append(edge)
            self._persist_if_enabled()

    def search_similar_nodes(
        self,
        query: str,
        top_k: int = 5,
        threshold: float = 0.85,
        graph_id: Optional[str] = None,
    ):
        import numpy as np

        graph_key = self._graph_key(graph_id)

        with self._lock:
            nodes = self._nodes.get(graph_key, {})
            if not nodes:
                return []
            embeddings = self._embeds.get(graph_key, {})
            qv = embed_text(query)
            scored = []
            for nid, node in nodes.items():
                vec = embeddings.get(nid)
                if vec is None:
                    continue
                sim = float(np.dot(qv, vec))
                if sim >= threshold:
                    scored.append(
                        {
                            "id": nid,
                            "name": node.properties.get("name", nid),
                            "score": sim,
                            "graph_id": node.graph_id,
                        }
                    )
            scored.sort(key=lambda x: x["score"], reverse=True)
            return scored[:top_k]

    def snapshot(
        self,
        limit_nodes: int = 200,
        limit_edges: int = 400,
        graph_id: Optional[str] = None,
    ):
        graph_key = self._graph_key(graph_id)
        with self._lock:
            node_limit = max(0, int(limit_nodes)) if isinstance(limit_nodes, int) else 200
            edge_limit = max(0, int(limit_edges)) if isinstance(limit_edges, int) else 400

            all_nodes = list(self._nodes.get(graph_key, {}).values())
            all_edges = list(self._edges.get(graph_key, []))

            nodes_slice = all_nodes[:node_limit]
            edges_slice = all_edges[:edge_limit]

            return {
                "generated_at": time.time(),
                "graph_id": self._graph_id_from_key(graph_key),
                "nodes": [node.model_dump() for node in nodes_slice],
                "edges": [edge.model_dump() for edge in edges_slice],
                "counts": {
                    "total_nodes": len(all_nodes),
                    "total_edges": len(all_edges),
                    "returned_nodes": len(nodes_slice),
                    "returned_edges": len(edges_slice),
                },
            }

    def clear(self):
        with self._lock:
            self._nodes.clear()
            self._edges.clear()
            self._embeds.clear()
            self._persist_if_enabled()

    def _load_from_disk(self) -> None:
        if not self._persist_path or not self._persist_path.exists():
            return

        try:
            raw = json.loads(self._persist_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return

        graphs_payload = raw.get("graphs")

        if graphs_payload:
            for graph_key, payload in graphs_payload.items():
                nodes = payload.get("nodes", [])
                edges = payload.get("edges", [])
                real_graph_id = self._graph_id_from_key(graph_key)

                for node_data in nodes:
                    try:
                        node = Node(**node_data)
                    except Exception:
                        continue
                    if node.graph_id is None:
                        node.graph_id = real_graph_id
                    key = self._graph_key(node.graph_id)
                    self._nodes[key][node.id] = node
                    name = node.properties.get("name", node.id)
                    self._embeds[key][node.id] = embed_text(name)

                for edge_data in edges:
                    try:
                        edge = Edge(**edge_data)
                    except Exception:
                        continue
                    if edge.graph_id is None:
                        edge.graph_id = real_graph_id
                    key = self._graph_key(edge.graph_id)
                    self._edges[key].append(edge)
            return

        # Legacy format
        nodes = raw.get("nodes", [])
        edges = raw.get("edges", [])
        graph_key = self._graph_key(None)

        for node_data in nodes:
            try:
                node = Node(**node_data)
            except Exception:
                continue
            if node.graph_id is None:
                node.graph_id = self._graph_id_from_key(graph_key)
            self._nodes[graph_key][node.id] = node
            name = node.properties.get("name", node.id)
            self._embeds[graph_key][node.id] = embed_text(name)

        for edge_data in edges:
            try:
                edge = Edge(**edge_data)
            except Exception:
                continue
            if edge.graph_id is None:
                edge.graph_id = self._graph_id_from_key(graph_key)
            self._edges[graph_key].append(edge)

    def _persist_if_enabled(self) -> None:
        if not self._persist_path:
            return

        try:
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            graphs_payload = {}
            for graph_key, nodes in self._nodes.items():
                edges = self._edges.get(graph_key, [])
                graphs_payload[graph_key] = {
                    "nodes": [node.model_dump() for node in nodes.values()],
                    "edges": [edge.model_dump() for edge in edges],
                }
            payload = {"version": 2, "graphs": graphs_payload}
            tmp_path = self._persist_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._persist_path)
        except Exception:
            # Persistence failures should not break runtime behaviour
            pass
