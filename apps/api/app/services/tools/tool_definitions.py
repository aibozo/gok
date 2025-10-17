"""Tool definitions for Gemini function calling."""
from google.genai import types


def get_knowledge_extraction_tool():
    """Define the extract_knowledge tool for Gemini."""
    return types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="extract_knowledge",
                description=(
                    "Extract and store a knowledge relationship between two entities. "
                    "Use this when you learn about relationships between people, organizations, "
                    "locations, or other entities. Examples: 'Trump met with Putin', "
                    "'Apple acquired Beats', 'Amazon is headquartered in Seattle'. "
                    "Include source information and your confidence in the relationship."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "source_entity": types.Schema(
                            type=types.Type.STRING,
                            description="First entity (e.g., 'Donald Trump', 'Apple Inc.')",
                        ),
                        "target_entity": types.Schema(
                            type=types.Type.STRING,
                            description="Second entity (e.g., 'Vladimir Putin', 'Microsoft')",
                        ),
                        "source_entity_type": types.Schema(
                            type=types.Type.STRING,
                            description="Entity type: Person, Organization, Location, Event, etc.",
                        ),
                        "target_entity_type": types.Schema(
                            type=types.Type.STRING,
                            description="Entity type: Person, Organization, Location, Event, etc.",
                        ),
                        "relationship": types.Schema(
                            type=types.Type.STRING,
                            description=(
                                "Relationship type as a verb phrase (e.g., 'met_with', 'acquired', "
                                "'located_in', 'works_for', 'competes_with', 'owns')"
                            ),
                        ),
                        "relationship_description": types.Schema(
                            type=types.Type.STRING,
                            description="Natural language description of the relationship",
                        ),
                        "source_name": types.Schema(
                            type=types.Type.STRING,
                            description="Source name (e.g., 'CNN', 'SEC Filing 10-K', 'Bloomberg', 'User statement')",
                        ),
                        "confidence": types.Schema(
                            type=types.Type.NUMBER,
                            description="Confidence score 0.0-1.0 (1.0=verified fact, 0.5=uncertain)",
                        ),
                        "source_url": types.Schema(
                            type=types.Type.STRING,
                            description="URL if available (optional)",
                        ),
                        "confidence_reasoning": types.Schema(
                            type=types.Type.STRING,
                            description="Brief explanation of why this confidence level (optional)",
                        ),
                        "context": types.Schema(
                            type=types.Type.STRING,
                            description="Additional context about the relationship (optional)",
                        ),
                        "timestamp": types.Schema(
                            type=types.Type.STRING,
                            description="When the relationship occurred, ISO format YYYY-MM-DD or approximate (e.g., '2023-04', '2024') (optional but HIGHLY RECOMMENDED for temporal events)",
                        ),
                        "amount": types.Schema(
                            type=types.Type.STRING,
                            description="For investments/acquisitions: amount in format '$10M', '$1.5B', etc. (optional)",
                        ),
                        "round": types.Schema(
                            type=types.Type.STRING,
                            description="For investments: funding round like 'Series A', 'Series B', 'Seed', 'Series F' (optional)",
                        ),
                        "event_type": types.Schema(
                            type=types.Type.STRING,
                            description="Specific event type for timeline: 'investment', 'acquisition', 'partnership', 'product_launch', etc. (optional)",
                        ),
                    },
                    required=[
                        "source_entity",
                        "target_entity",
                        "source_entity_type",
                        "target_entity_type",
                        "relationship",
                        "relationship_description",
                        "source_name",
                        "confidence",
                    ],
                ),
            )
        ]
    )


def get_available_tools():
    """Get all available tools for Gemini function calling."""
    return [get_web_search_tool(), get_knowledge_extraction_tool()]


def get_web_search_tool():
    """Define the search_web tool for Gemini."""
    return types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="search_web",
                description=(
                    "Search the web using the configured providers (Tavily, Brave, or DuckDuckGo). "
                    "Use this to gather recent information from trusted sources before extracting knowledge."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(
                            type=types.Type.STRING,
                            description="Search query to run on the web.",
                        ),
                        "max_results": types.Schema(
                            type=types.Type.INTEGER,
                            description="Maximum number of results to return (default 5).",
                        ),
                    },
                    required=["query"],
                ),
            )
        ]
    )
