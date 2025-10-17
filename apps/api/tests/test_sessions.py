import time

from fastapi.testclient import TestClient

from app.main import app
from app.services import session_store


session_store.configure_for_tests(":memory:", ttl_seconds=1.5)
client = TestClient(app)


def setup_function(_):
    session_store.clear_for_tests()


def test_create_and_list_sessions():
    resp = client.post("/sessions/", json={"title": "My chat"})
    assert resp.status_code == 200
    session = resp.json()
    assert session["title"] == "My chat"

    resp_list = client.get("/sessions/")
    assert resp_list.status_code == 200
    sessions = resp_list.json()
    assert len(sessions) == 1
    assert sessions[0]["id"] == session["id"]


def test_rename_and_delete_session():
    session = client.post("/sessions/", json={"title": "Original"}).json()
    session_id = session["id"]

    renamed = client.put(f"/sessions/{session_id}", json={"title": "Updated"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Updated"

    deleted = client.delete(f"/sessions/{session_id}")
    assert deleted.status_code == 200

    missing = client.get("/sessions/")
    assert missing.json() == []


def test_upload_and_list_files():
    session = client.post("/sessions/", json={}).json()
    session_id = session["id"]
    files_resp = client.get(f"/sessions/{session_id}/files")
    assert files_resp.status_code == 200
    assert files_resp.json() == []

    upload = client.post(
        f"/sessions/{session_id}/files",
        files={"file": ("notes.txt", b"Hello world", "text/plain")},
    )
    assert upload.status_code == 200
    file_info = upload.json()
    assert file_info["name"] == "notes.txt"

    files = client.get(f"/sessions/{session_id}/files").json()
    assert len(files) == 1
    assert files[0]["name"] == "notes.txt"


def test_messages_roundtrip_and_export():
    session = client.post("/sessions/", json={"title": "History"}).json()
    session_id = session["id"]
    payload = [{"role": "user", "content": "hello"}]
    put = client.put(f"/sessions/{session_id}/messages", json=payload)
    assert put.status_code == 200
    fetched = client.get(f"/sessions/{session_id}/messages").json()
    assert fetched == payload

    export = client.get(f"/sessions/{session_id}/export").json()
    assert export["session"]["id"] == session_id
    assert export["messages"] == payload
    assert export["files"] == []


def test_ttl_prunes_old_sessions():
    session_store.set_ttl(0.5)
    client.post("/sessions", json={}).json()
    assert client.get("/sessions/").json()
    time.sleep(1.0)
    # Trigger pruning
    assert client.get("/sessions/").json() == []
