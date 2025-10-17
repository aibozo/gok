from pydantic import BaseModel, Field
from typing import Dict, Any, List, Optional
from datetime import datetime


class Node(BaseModel):
    id: str
    label: str = "Concept"
    properties: Dict[str, Any] = Field(default_factory=dict)
    graph_id: Optional[str] = None


class Artifact(BaseModel):
    """Source artifact (document, URL, etc.) supporting a relationship."""
    type: str  # "url", "file", "document", "api_response"
    location: str  # URL or file path
    snippet: Optional[str] = None  # Relevant excerpt
    metadata: Dict[str, Any] = Field(default_factory=dict)  # Extra info like author, date, etc


class Edge(BaseModel):
    source: str
    target: str
    type: str = "RELATES_TO"
    properties: Dict[str, Any] = Field(default_factory=dict)
    graph_id: Optional[str] = None


class KnowledgeExtraction(BaseModel):
    """Structured knowledge extraction from LLM with provenance."""

    # Entity information
    source_entity: str = Field(description="First entity (e.g., 'Donald Trump', 'Apple Inc.')")
    target_entity: str = Field(description="Second entity (e.g., 'Vladimir Putin', 'Microsoft')")
    source_entity_type: str = Field(description="Entity type: Person, Organization, Location, etc.")
    target_entity_type: str = Field(description="Entity type: Person, Organization, Location, etc.")

    # Relationship
    relationship: str = Field(description="Relationship type (e.g., 'met_with', 'acquired', 'located_in')")
    relationship_description: str = Field(description="Natural language description of the relationship")

    # Provenance & confidence
    source_name: str = Field(description="Source name (e.g., 'CNN', 'SEC Filing 10-K', 'Bloomberg')")
    source_url: Optional[str] = Field(default=None, description="URL if available")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score 0.0-1.0")
    confidence_reasoning: Optional[str] = Field(default=None, description="Why this confidence level")

    # Artifacts
    artifacts: List[Artifact] = Field(default_factory=list, description="Supporting documents/links")

    # Temporal & context
    timestamp: Optional[datetime] = Field(default=None, description="When the relationship occurred")
    extracted_at: datetime = Field(default_factory=datetime.utcnow, description="When extracted")
    context: Optional[str] = Field(default=None, description="Additional context")
