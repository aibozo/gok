from typing import List, Optional

from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel, Field

from ..services import session_store
from .chat import Message as ChatMessage


router = APIRouter(prefix="/sessions")


class SessionCreate(BaseModel):
    title: Optional[str] = None


class SessionUpdate(BaseModel):
    title: str = Field(..., min_length=1)


class SessionResponse(BaseModel):
    id: str
    title: str
    created_at: float
    updated_at: float
    file_count: int = 0
    active_graph_id: Optional[str] = None


class GraphResponse(BaseModel):
    id: str
    name: str
    created_at: float


class GraphCreate(BaseModel):
    name: Optional[str] = None


class SessionGraphUpdate(BaseModel):
    graph_id: Optional[str] = None


class SessionGraphStatus(BaseModel):
    session_id: str
    active_graph_id: Optional[str]


class FileResponse(BaseModel):
    id: str
    name: str
    uploaded_at: float


class SessionExportResponse(BaseModel):
    session: SessionResponse
    messages: List[ChatMessage]
    files: List[FileResponse]


@router.get("/", response_model=List[SessionResponse])
async def list_sessions():
    sessions = session_store.list_sessions()
    return [
        SessionResponse(
            id=s.id,
            title=s.title,
            created_at=s.created_at,
            updated_at=s.updated_at,
            file_count=s.file_count,
            active_graph_id=s.active_graph_id,
        )
        for s in sessions
    ]


@router.post("/", response_model=SessionResponse)
async def create_session(payload: SessionCreate):
    record = session_store.create_session(payload.title)
    return SessionResponse(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
        file_count=record.file_count,
        active_graph_id=record.active_graph_id,
    )


@router.put("/{session_id}", response_model=SessionResponse)
async def rename_session(session_id: str, payload: SessionUpdate):
    record = session_store.rename_session(session_id, payload.title)
    if not record:
        raise HTTPException(status_code=404, detail="session not found")
    return SessionResponse(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
        file_count=record.file_count,
        active_graph_id=record.active_graph_id,
    )


@router.delete("/{session_id}")
async def delete_session(session_id: str):
    removed = session_store.delete_session(session_id)
    if not removed:
        raise HTTPException(status_code=404, detail="session not found")
    return {"status": "ok"}


@router.get("/graphs", response_model=List[GraphResponse])
async def list_graphs_route():
    graphs = session_store.list_graphs()
    return [GraphResponse(id=g.id, name=g.name, created_at=g.created_at) for g in graphs]


@router.post("/graphs", response_model=GraphResponse)
async def create_graph_route(payload: GraphCreate):
    record = session_store.create_graph(payload.name)
    return GraphResponse(id=record.id, name=record.name, created_at=record.created_at)


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(session_id: str):
    record = session_store.get_session(session_id)
    if not record:
        raise HTTPException(status_code=404, detail="session not found")
    return SessionResponse(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
        file_count=record.file_count,
        active_graph_id=record.active_graph_id,
    )


@router.get("/{session_id}/graph", response_model=SessionGraphStatus)
async def get_session_graph_route(session_id: str):
    record = session_store.get_session(session_id)
    if not record:
        raise HTTPException(status_code=404, detail="session not found")
    return SessionGraphStatus(session_id=session_id, active_graph_id=record.active_graph_id)


@router.put("/{session_id}/graph", response_model=SessionGraphStatus)
async def set_session_graph_route(session_id: str, payload: SessionGraphUpdate):
    record = session_store.set_session_graph(session_id, payload.graph_id)
    if not record:
        raise HTTPException(status_code=404, detail="session or graph not found")
    return SessionGraphStatus(session_id=session_id, active_graph_id=record.active_graph_id)


@router.post("/{session_id}/graph", response_model=SessionGraphStatus)
async def create_and_attach_graph_route(session_id: str, payload: GraphCreate):
    if not session_store.get_session(session_id):
        raise HTTPException(status_code=404, detail="session not found")
    graph = session_store.create_graph(payload.name)
    record = session_store.set_session_graph(session_id, graph.id)
    if not record:
        raise HTTPException(status_code=500, detail="failed to attach graph")
    return SessionGraphStatus(session_id=session_id, active_graph_id=record.active_graph_id)


@router.get("/{session_id}/files", response_model=List[FileResponse])
async def list_files(session_id: str):
    if not session_store.get_session(session_id):
        raise HTTPException(status_code=404, detail="session not found")
    files = session_store.list_files(session_id)
    return [FileResponse(id=f.id, name=f.name, uploaded_at=f.uploaded_at) for f in files]


@router.post("/{session_id}/files", response_model=FileResponse)
async def upload_file(session_id: str, file: UploadFile = File(...)):
    try:
        content_bytes = await file.read()
        content = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="only UTF-8 text files supported")
    record = session_store.add_file(session_id, file.filename or "uploaded.txt", content)
    if not record:
        raise HTTPException(status_code=404, detail="session not found")
    return FileResponse(id=record.id, name=record.name, uploaded_at=record.uploaded_at)


@router.get("/{session_id}/messages", response_model=List[ChatMessage])
async def get_messages(session_id: str):
    if not session_store.get_session(session_id):
        raise HTTPException(status_code=404, detail="session not found")
    messages = session_store.get_messages(session_id)
    return [ChatMessage(**m) for m in messages]


@router.put("/{session_id}/messages")
async def put_messages(session_id: str, messages: List[ChatMessage]):
    if not session_store.get_session(session_id):
        session_store.ensure_session(session_id)
    payload = [m.model_dump() for m in messages]
    session_store.save_messages(session_id, payload)
    return {"status": "ok", "count": len(payload)}


@router.get("/{session_id}/export", response_model=SessionExportResponse)
async def export_session(session_id: str):
    data = session_store.export_session(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="session not found")
    session = data["session"]
    files = data["files"]
    messages = data["messages"]
    return SessionExportResponse(
        session=SessionResponse(**session),
        messages=[ChatMessage(**m) for m in messages],
        files=[
            FileResponse(id=f["id"], name=f["name"], uploaded_at=f["uploaded_at"]) for f in files
        ],
    )
