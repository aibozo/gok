#!/usr/bin/env bash
set -euo pipefail
echo "Seeding in-memory KG with a tiny starter set..."
curl -s -X POST localhost:8000/graph/upsert -H "Content-Type: application/json" -d '{
  "nodes": [{"id": "python", "label": "Concept", "properties": {"name":"Python"}}],
  "edges": []
}' | jq .
