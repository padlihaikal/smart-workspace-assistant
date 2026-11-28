from fastapi.testclient import TestClient
from src.main import app
from datetime import datetime, timedelta, timezone
from jose import jwt
from config.config import SECRET_KEY
import uuid
from types import SimpleNamespace

client = TestClient(app)

def test_root():
    response = client.get("/")
    assert response.status_code == 200

def test_get_tasks_without_token():
    response = client.get("/tasks")
    assert response.status_code == 401

def get_auth_headers():
    unique_username = f"testuser_{uuid.uuid4().hex[:8]}"

    response = client.post("/users", json={
        "username": unique_username,
        "password": "testpass123",
        "email": f"{unique_username}@test.com"
        })
    assert response.status_code == 200

    response = client.post("/login", data={
        "username": unique_username,
        "password": "testpass123"
    })
    assert response.status_code == 200
    token = response.json()["access_token"]

    return {"Authorization": f"Bearer {token}"}

def test_create_user_and_login():
    unique_username = f"testuser_{uuid.uuid4().hex[:8]}"

    response = client.post("/users", json={
        "username": unique_username,
        "password": "testpass123",
        "email": f"{unique_username}@test.com"
        })
    assert response.status_code == 200

    response = client.post("/login", data={
        "username": unique_username,
        "password": "testpass123"
    })
    assert response.status_code == 200
    token = response.json()["access_token"]

    response = client.get("/tasks", headers={
        "Authorization": f"Bearer {token}"
    })
    assert response.status_code == 200

def test_create_duplicate_user():
    username = f"testuser_{uuid.uuid4().hex[:8]}"

    response = client.post("/users", json={
        "username": username,
        "password": "testpass123",
        "email": f"{username}@test.com"
    })
    assert response.status_code == 200

    response = client.post("/users", json={
        "username": username,
        "password": "testpass123",
        "email": f"{username}@test.com"
    })
    assert response.status_code == 409

def test_expire_token():
    unique_username = f"testuser_{uuid.uuid4().hex[:8]}"

    response = client.post("/users", json={
        "username": unique_username,
        "password": "testpass123",
        "email": f"{unique_username}@test.com"
        })
    assert response.status_code == 200

    expire = datetime.now(timezone.utc) - timedelta(minutes=5)

    token = jwt.encode(
        {
            "sub" : unique_username,
            "exp" : expire,
        },
        SECRET_KEY,
        algorithm = "HS256"
    )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    response = client.get(
        "/tasks/",
        headers=headers
    )
    assert response.status_code == 401

def test_upload_document_without_token():
    response = client.post(
        "/documents",
        files={
            "file": ("a.txt", b"hello world", "text/plain")
        }
    )

    assert response.status_code == 401

def test_upload_document_success():
    unique_username = f"testuser_{uuid.uuid4().hex[:8]}"

    response = client.post("/users", json={
        "username": unique_username,
        "password": "testpass123",
        "email": f"{unique_username}@test.com"
    })

    assert response.status_code == 200

    response = client.post("/login", data={
        "username": unique_username,
        "password": "testpass123"
    })

    token = response.json()["access_token"]

    headers = {
        "Authorization": f"Bearer {token}"
    }

    response = client.post(
        "/documents",
        files={
            "file": ("a.txt", b"hello world", "text/plain")
        },
        headers=headers
    )

    assert response.status_code == 200
    assert "id" in response.json()
    assert "file_name" in response.json()
    assert "text" not in response.json()

def test_get_document_without_token():
    response = client.get("/documents")
    assert response.status_code == 401

def test_get_document_ownership():
    headers_a = get_auth_headers()
    
    response = client.post(
        "/documents",
        files={
            "file": ("a.txt", b"hello world", "text/plain")
        },
        headers=headers_a
    )

    headers_b = get_auth_headers()
    response = client.get("/documents", headers=headers_b)

    assert response.status_code == 200
    assert response.json() == []

    response = client.get("/documents", headers=headers_a)

    assert response.status_code == 200
    assert response.json()[0]["file_name"] == "a.txt"

def test_get_document_with_id():
    response = client.get("/documents/1")
    assert response.status_code == 401

    headers_a = get_auth_headers()

    response = client.post(
        "/documents",
        files={
            "file": ("a.txt", b"hello world", "text/plain")
        },
        headers=headers_a
    )

    assert response.status_code == 200
    document_id = response.json()["id"]
    
    response = client.get(
        f"/documents/{document_id}",
        headers=headers_a
        )


    assert response.status_code == 200
    assert response.json()["file_name"] == "a.txt"

    headers_b = get_auth_headers()

    response = client.get(
        f"/documents/{document_id}",
        headers=headers_b
    )

    assert response.status_code == 404

def test_upload_indexes_document(monkeypatch):
    calls = []

    def fake_add_chunks(user_id: int, document_id: int, file_name: str, chunks: list[str]) -> None:
        calls.append((user_id, document_id, file_name, chunks))

    monkeypatch.setattr("src.main.add_chunks", fake_add_chunks)
    header = get_auth_headers()
    
    response = client.post(
        "/documents",
        files={
            "file": ("a.txt", b"hello world")
        },
        headers=header
    )

    assert response.status_code == 200
    document_id = response.json()["id"]
    assert len(calls) == 1
    assert document_id == calls[0][1]
    assert calls[0][2] == "a.txt"
    assert calls[0][3] == ["hello world"]


def test_ask_success(monkeypatch):
    monkeypatch.setattr(
        "src.main.search_chunks",
        lambda *args: [
            {
                "document_id": 1,
                "file_name": "a.txt",
                "text": "chunk_text",
                "distance": 0.1
            },
            {
                "document_id": 1,
                "file_name": "a.txt",
                "text": "chunk_text",
                "distance": 0.2
            },
            {
                "document_id": 2,
                "file_name": "b.txt",
                "text": "another_chunk",
                "distance": 0.3
            }
        ]
    )
    monkeypatch.setattr("src.main.build_context", lambda chunks: "context")
    monkeypatch.setattr(
        "src.main.generate_answer",
        lambda question, context: "Test answer [1]"
    )

    headers = get_auth_headers()
    response = client.post(
        "/ask",
        json={"question": "What is this document about?"},
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "Test answer [1]"
    assert len(response.json()["sources"]) == 2


def test_ask_without_chunks(monkeypatch):
    monkeypatch.setattr("src.main.search_chunks", lambda *args: [])
    monkeypatch.setattr(
        "src.main.generate_answer",
        lambda *args: (_ for _ in ()).throw(AssertionError("LLM called"))
    )

    headers = get_auth_headers()
    response = client.post(
        "/ask",
        json={"question": "What is this document about?"},
        headers=headers
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "I don't know based on your documents."
    assert response.json()["sources"] == []


def test_ask_llm_failure(monkeypatch):
    monkeypatch.setattr(
        "src.main.search_chunks",
        lambda *args: [
            {
                "document_id":1,
                "file_name":"a.txt",
                "text": "chunk_text",
                "distance": 0.1
            }
        ]
    )
    monkeypatch.setattr("src.main.build_context", lambda chunks: "context")

    def fake_generate_answer(*args):
        raise Exception("LLM connection failed")

    monkeypatch.setattr("src.main.generate_answer", fake_generate_answer)

    headers = get_auth_headers()
    response = client.post(
        "/ask",
        json={"question": "What is this document about?"},
        headers=headers
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Failed to generate an answer."


def test_conversation_authentication_and_validation():
    # Tanpa token: POST harus ditolak
    response = client.post("/conversations")
    assert response.status_code == 401

    # Tanpa token: GET harus ditolak
    response = client.get("/conversations/1/messages")
    assert response.status_code == 401

    # Dengan token, tetapi judul kosong: harus ditolak
    headers = get_auth_headers()

    response = client.post(
        "/conversations",
        json={"title": ""},
        headers=headers
    )
    assert response.status_code == 422


def test_conversation_ownership():
    headers_a = get_auth_headers()
    headers_b = get_auth_headers()

    response = client.post(
        "/conversations",
        json={"title": "Chat A"},
        headers=headers_a
    )
    assert response.status_code == 200

    conversation = response.json()
    assert "id" in conversation
    assert conversation["title"] == "Chat A"
    assert "user_id" not in conversation

    conversation_id = conversation["id"]
    response = client.get(
        f"/conversations/{conversation_id}/messages",
        headers=headers_a
    )
    assert response.status_code == 200
    assert response.json() == []

    response = client.get(
        f"/conversations/{conversation_id}/messages",
        headers=headers_b
    )
    assert response.status_code == 404

    response = client.get(
        "/conversations/999999999/messages",
        headers=headers_a
    )
    assert response.status_code == 404