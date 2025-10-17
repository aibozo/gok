from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from fastapi.responses import Response

# Import configuration so defaults are loaded at startup
from .routes.health import router as health_router
from .config_loader import CONFIG
from .routes.chat import router as chat_router
from .routes.graph import router as graph_router
from .routes.sessions import router as sessions_router
from .routes.research import router as research_router

app = FastAPI(title="Agentic KG API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(chat_router)
app.include_router(graph_router)
app.include_router(sessions_router)
app.include_router(research_router)


@app.get("/metrics")
async def metrics_endpoint() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
