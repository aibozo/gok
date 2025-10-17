# ADR-0001: Initial Architecture

- **Status**: Accepted
- **Context**: We need a minimal stack that runs locally with or without external APIs.
- **Decision**: Python FastAPI backend, static web prototype, in-memory KG with pluggable Neo4j.
- **Consequences**: Quick start and CI are simple; we accept limited UI polish initially.
