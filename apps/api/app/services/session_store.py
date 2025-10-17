from __future__ import annotations
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from ..config_loader import CONFIG
from .orchestrator.state import AgentState


@dataclass
class FileRecord:
    id: str
    name: str
    content: str
    uploaded_at: float


@dataclass
class SessionRecord:
    id: str
    title: str
    created_at: float
    updated_at: float
    file_count: int = 0
    active_graph_id: Optional[str] = None


@dataclass
class GraphRecord:
    id: str
    name: str
    created_at: float


_DB_LOCK = threading.Lock()
_CONN: Optional[sqlite3.Connection] = None
_DB_PATH = CONFIG.sessions.db_path or ""
_TTL_SECONDS = float(CONFIG.sessions.ttl_seconds)


def _ensure_connection() -> sqlite3.Connection:
    global _CONN
    with _DB_LOCK:
        if _CONN is not None:
            return _CONN

        path = _resolve_db_path()
        if path != ":memory":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _create_schema(conn)
        _CONN = conn
        return conn


def _resolve_db_path() -> str:
    global _DB_PATH
    if not _DB_PATH:
        data_dir = Path.cwd() / "data"
        data_dir.mkdir(exist_ok=True)
        _DB_PATH = str(data_dir / "sessions.db")
    else:
        if _DB_PATH != ":memory:":
            resolved = Path(_DB_PATH)
            if not resolved.is_absolute():
                resolved = Path.cwd() / resolved
            resolved.parent.mkdir(parents=True, exist_ok=True)
            _DB_PATH = str(resolved)
    return _DB_PATH


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Ensure a column exists on a table, adding it if missing."""
    existing = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS files (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            name TEXT NOT NULL,
            content TEXT NOT NULL,
            uploaded_at REAL NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            session_id TEXT NOT NULL,
            position INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            PRIMARY KEY(session_id, position),
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS prompt_cache (
            cache_key TEXT PRIMARY KEY,
            session_id TEXT,
            intent TEXT,
            prompt TEXT NOT NULL,
            response TEXT NOT NULL,
            created_at REAL NOT NULL,
            ttl REAL NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_prompt_cache_session ON prompt_cache(session_id);

        CREATE TABLE IF NOT EXISTS transcript_index (
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at REAL NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_transcript_session ON transcript_index(session_id);
        CREATE INDEX IF NOT EXISTS idx_transcript_text ON transcript_index(content);

        CREATE TABLE IF NOT EXISTS graphs (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS research_jobs (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            state_json TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at REAL NOT NULL,
            created_at REAL NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_research_jobs_session ON research_jobs(session_id);
        """
    )
    _ensure_column(conn, "sessions", "active_graph_id", "TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_graph_history (
            session_id TEXT NOT NULL,
            graph_id TEXT NOT NULL,
            linked_at REAL NOT NULL,
            PRIMARY KEY(session_id, graph_id),
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE,
            FOREIGN KEY(graph_id) REFERENCES graphs(id) ON DELETE CASCADE
        )
        """
    )
    conn.commit()


def configure_for_tests(db_path: str = ":memory:", ttl_seconds: float = 604800.0) -> None:
    """Reset the store to use a different database path (tests only)."""

    global _CONN, _DB_PATH, _TTL_SECONDS
    with _DB_LOCK:
        if _CONN is not None:
            _CONN.close()
        _CONN = None
        _DB_PATH = db_path
        _TTL_SECONDS = ttl_seconds
    _ensure_connection()


def set_ttl(seconds: float) -> None:
    global _TTL_SECONDS
    _TTL_SECONDS = seconds


def save_research_state(state: AgentState) -> None:
    """Persist the latest agent state snapshot."""
    conn = _ensure_connection()
    payload = state.to_json()
    with _DB_LOCK:
        conn.execute(
            """
            INSERT INTO research_jobs (id, session_id, state_json, status, updated_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                session_id=excluded.session_id,
                state_json=excluded.state_json,
                status=excluded.status,
                updated_at=excluded.updated_at
            """,
            (
                state.job_id,
                state.session_id,
                payload,
                state.status,
                state.updated_at,
                state.created_at,
            ),
        )
        conn.commit()


def get_research_state(job_id: str) -> Optional[AgentState]:
    """Load a stored agent state by job identifier."""
    conn = _ensure_connection()
    with _DB_LOCK:
        row = conn.execute(
            "SELECT state_json FROM research_jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if not row:
        return None
    return AgentState.from_json(row["state_json"])


def list_research_states(session_id: Optional[str] = None) -> List[AgentState]:
    """Return job states for a session (or all sessions if session_id not provided)."""
    conn = _ensure_connection()
    with _DB_LOCK:
        if session_id:
            rows = conn.execute(
                "SELECT state_json FROM research_jobs WHERE session_id = ? ORDER BY updated_at DESC",
                (session_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT state_json FROM research_jobs ORDER BY updated_at DESC"
            ).fetchall()
    return [AgentState.from_json(row["state_json"]) for row in rows]


def delete_research_state(job_id: str) -> None:
    """Remove a stored job."""
    conn = _ensure_connection()
    with _DB_LOCK:
        conn.execute("DELETE FROM research_jobs WHERE id = ?", (job_id,))
        conn.commit()


def create_session(title: Optional[str] = None) -> SessionRecord:
    conn = _ensure_connection()
    now = time.time()
    session_id = str(uuid.uuid4())
    with _DB_LOCK:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at, active_graph_id) VALUES (?, ?, ?, ?, NULL)",
            (session_id, title or "New Conversation", now, now),
        )
        conn.commit()
    _prune_expired(conn)
    record = get_session(session_id)
    if record:
        ensure_session_graph(record.id)
        return get_session(session_id) or record
    return SessionRecord(
        id=session_id, title=title or "New Conversation", created_at=now, updated_at=now
    )


def ensure_session(session_id: str, title: Optional[str] = None) -> SessionRecord:
    existing = get_session(session_id)
    if existing:
        return existing
    conn = _ensure_connection()
    now = time.time()
    with _DB_LOCK:
        conn.execute(
            "INSERT OR REPLACE INTO sessions (id, title, created_at, updated_at, active_graph_id) VALUES (?, ?, ?, ?, (SELECT active_graph_id FROM sessions WHERE id = ?))",
            (session_id, title or "Conversation", now, now, session_id),
        )
        conn.commit()
    record = get_session(session_id)
    if record:
        ensure_session_graph(record.id)
        return get_session(session_id) or record
    return SessionRecord(
        id=session_id, title=title or "Conversation", created_at=now, updated_at=now
    )


def list_sessions() -> List[SessionRecord]:
    conn = _ensure_connection()
    _prune_expired(conn)
    with _DB_LOCK:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, s.updated_at, s.active_graph_id,
                   (SELECT COUNT(*) FROM files f WHERE f.session_id = s.id) AS file_count
            FROM sessions s
            ORDER BY s.updated_at DESC
            """
        ).fetchall()
    return [
        SessionRecord(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            file_count=row["file_count"],
            active_graph_id=row["active_graph_id"],
        )
        for row in rows
    ]


def get_session(session_id: str) -> Optional[SessionRecord]:
    conn = _ensure_connection()
    with _DB_LOCK:
        row = conn.execute(
            "SELECT id, title, created_at, updated_at, active_graph_id FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    if not row:
        return None
    file_count = _count_files(conn, session_id)
    return SessionRecord(
        id=row["id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        file_count=file_count,
        active_graph_id=row["active_graph_id"],
    )


def list_graphs() -> List[GraphRecord]:
    conn = _ensure_connection()
    with _DB_LOCK:
        rows = conn.execute(
            "SELECT id, name, created_at FROM graphs ORDER BY created_at DESC"
        ).fetchall()
    return [GraphRecord(id=row["id"], name=row["name"], created_at=row["created_at"]) for row in rows]


def get_graph(graph_id: str) -> Optional[GraphRecord]:
    conn = _ensure_connection()
    with _DB_LOCK:
        row = conn.execute(
            "SELECT id, name, created_at FROM graphs WHERE id = ?",
            (graph_id,),
        ).fetchone()
    if not row:
        return None
    return GraphRecord(id=row["id"], name=row["name"], created_at=row["created_at"])


def create_graph(name: Optional[str] = None) -> GraphRecord:
    conn = _ensure_connection()
    graph_id = str(uuid.uuid4())
    now = time.time()
    graph_name = name or f"Graph {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(now))}"
    with _DB_LOCK:
        conn.execute(
            "INSERT INTO graphs (id, name, created_at) VALUES (?, ?, ?)",
            (graph_id, graph_name, now),
        )
        conn.commit()
    return GraphRecord(id=graph_id, name=graph_name, created_at=now)


def set_session_graph(session_id: str, graph_id: Optional[str]) -> Optional[SessionRecord]:
    conn = _ensure_connection()
    if not get_session(session_id):
        return None

    if graph_id is not None and not get_graph(graph_id):
        return None

    now = time.time()
    with _DB_LOCK:
        conn.execute(
            "UPDATE sessions SET active_graph_id = ?, updated_at = ? WHERE id = ?",
            (graph_id, now, session_id),
        )
        if graph_id is not None:
            conn.execute(
                "INSERT OR IGNORE INTO session_graph_history (session_id, graph_id, linked_at) VALUES (?, ?, ?)",
                (session_id, graph_id, now),
            )
        conn.commit()

    return get_session(session_id)


def get_session_graph(session_id: str) -> Optional[str]:
    record = get_session(session_id)
    if not record:
        return None
    return record.active_graph_id


def ensure_session_graph(session_id: str) -> Optional[str]:
    record = get_session(session_id)
    if not record:
        return None
    if record.active_graph_id:
        return record.active_graph_id

    suggested_name = (record.title or "Session") + " Graph"
    graph = create_graph(suggested_name)
    updated = set_session_graph(session_id, graph.id)
    if updated and updated.active_graph_id:
        return updated.active_graph_id
    return None


def rename_session(session_id: str, title: str) -> Optional[SessionRecord]:
    conn = _ensure_connection()
    now = time.time()
    with _DB_LOCK:
        cur = conn.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title, now, session_id),
        )
        conn.commit()
    if cur.rowcount == 0:
        return None
    return get_session(session_id)


def delete_session(session_id: str) -> bool:
    conn = _ensure_connection()
    with _DB_LOCK:
        cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.commit()
        return cur.rowcount > 0


def add_file(session_id: str, name: str, content: str) -> Optional[FileRecord]:
    conn = _ensure_connection()
    now = time.time()
    with _DB_LOCK:
        exists = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not exists:
            return None
        file_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO files (id, session_id, name, content, uploaded_at) VALUES (?, ?, ?, ?, ?)",
            (file_id, session_id, name, content, now),
        )
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        conn.commit()
    return FileRecord(id=file_id, name=name, content=content, uploaded_at=now)


def list_files(session_id: str) -> List[FileRecord]:
    conn = _ensure_connection()
    with _DB_LOCK:
        rows = conn.execute(
            "SELECT id, name, content, uploaded_at FROM files WHERE session_id = ? ORDER BY uploaded_at ASC",
            (session_id,),
        ).fetchall()
    return [
        FileRecord(
            id=row["id"], name=row["name"], content=row["content"], uploaded_at=row["uploaded_at"]
        )
        for row in rows
    ]


def save_messages(session_id: str, messages: Iterable[dict]) -> None:
    conn = _ensure_connection()
    now = time.time()
    with _DB_LOCK:
        conn.execute(
            "INSERT OR IGNORE INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (
                session_id,
                "Conversation",
                now,
                now,
            ),
        )
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM transcript_index WHERE session_id = ?", (session_id,))
        for idx, msg in enumerate(messages):
            conn.execute(
                "INSERT INTO messages (session_id, position, role, content) VALUES (?, ?, ?, ?)",
                (session_id, idx, msg.get("role", "user"), msg.get("content", "")),
            )
            conn.execute(
                "INSERT INTO transcript_index (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (
                    session_id,
                    msg.get("role", "user"),
                    msg.get("content", ""),
                    now,
                ),
            )
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        conn.commit()


def get_messages(session_id: str) -> List[dict]:
    conn = _ensure_connection()
    with _DB_LOCK:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY position ASC",
            (session_id,),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in rows]


def export_session(session_id: str) -> Optional[dict]:
    session = get_session(session_id)
    if not session:
        return None
    files = list_files(session_id)
    messages = get_messages(session_id)
    return {
        "session": {
            "id": session.id,
            "title": session.title,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "file_count": session.file_count,
        },
        "messages": messages,
        "files": [
            {
                "id": f.id,
                "name": f.name,
                "uploaded_at": f.uploaded_at,
                "content": f.content,
            }
            for f in files
        ],
    }


def clear_for_tests():
    conn = _ensure_connection()
    with _DB_LOCK:
        conn.execute("DELETE FROM files")
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM sessions")
        conn.commit()


def _count_files(conn: sqlite3.Connection, session_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM files WHERE session_id = ?", (session_id,)
    ).fetchone()
    return row["c"] if row else 0


def _prune_expired(conn: sqlite3.Connection) -> None:
    if _TTL_SECONDS <= 0:
        return
    cutoff = time.time() - _TTL_SECONDS
    with _DB_LOCK:
        conn.execute("DELETE FROM sessions WHERE updated_at < ?", (cutoff,))
        conn.commit()
