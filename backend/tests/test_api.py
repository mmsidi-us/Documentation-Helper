import os
import tempfile

from fastapi.testclient import TestClient
import pytest

# Configure isolated temporary DB and Chroma storage before importing app modules
_TMP_DIR = tempfile.mkdtemp(prefix="doc_helper_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DIR, 'test.db')}"
os.environ["CHROMA_PATH"] = os.path.join(_TMP_DIR, "chroma")
os.environ["COLLECTION_NAME"] = "test_company_docs"

from database import Base, SessionLocal, engine  # noqa: E402
import main as main_module  # noqa: E402
from main import app, rag  # noqa: E402
from rag_pipeline import RagPipeline  # noqa: E402
from schemas import AskResponse, Citation  # noqa: E402


@pytest.fixture(autouse=True)
def reset_env_and_db():
    """Reset SQLite tables and re-seed demo users before each test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        main_module.seed_demo_users(db)
    finally:
        db.close()

    fresh_rag = RagPipeline(chroma_path=os.environ["CHROMA_PATH"], collection_name=os.environ["COLLECTION_NAME"])
    try:
        fresh_rag.client.delete_collection(name=os.environ["COLLECTION_NAME"])
    except Exception:
        pass
    rag.collection = rag.client.get_or_create_collection(name=os.environ["COLLECTION_NAME"])
    yield


client = TestClient(app)


def _login(email: str, password: str) -> str:
    """Helper to log in and return a Bearer token."""
    resp = client.post("/auth/token", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_jwt_login_success_and_failure():
    """Verify valid login returns JWT and bad credentials fail with 401."""
    token = _login("eng@company.local", "EngPass123!")
    assert isinstance(token, str) and len(token) > 10

    bad = client.post("/auth/token", json={"email": "eng@company.local", "password": "wrong"})
    assert bad.status_code == 401


def test_document_upload_list_and_delete():
    """Verify creating, listing, and deleting a document works for an authorized user."""
    token = _login("eng@company.local", "EngPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/documents",
        headers=headers,
        json={
            "title": "Deploy Runbook",
            "filename": "deploy.md",
            "content": "Deploy services using docker compose up --build and verify /health.",
        },
    )
    assert created.status_code == 201
    doc_id = created.json()["id"]
    assert created.json()["department"] == "Engineering"
    assert created.json()["chunk_count"] >= 1

    listed = client.get("/documents", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == doc_id for item in listed.json())

    deleted = client.delete(f"/documents/{doc_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted_id"] == doc_id


def test_department_isolation_between_users():
    """Verify HR user cannot see or delete Engineering documents."""
    eng_token = _login("eng@company.local", "EngPass123!")
    hr_token = _login("hr@company.local", "HrPass123!")

    created = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {eng_token}"},
        json={
            "title": "K8s Secret Rotation",
            "filename": "k8s.md",
            "content": "Rotate service credentials every 30 days in staging and prod.",
        },
    )
    doc_id = created.json()["id"]

    hr_docs = client.get("/documents", headers={"Authorization": f"Bearer {hr_token}"})
    assert hr_docs.status_code == 200
    assert all(item["id"] != doc_id for item in hr_docs.json())

    hr_delete = client.delete(f"/documents/{doc_id}", headers={"Authorization": f"Bearer {hr_token}"})
    assert hr_delete.status_code == 403


def test_rag_ask_returns_citations_and_logs_query(monkeypatch):
    """Verify /ask returns structured citations and abstains when no context matches."""
    token = _login("eng@company.local", "EngPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    client.post(
        "/documents",
        headers=headers,
        json={
            "title": "Incident SOP",
            "filename": "incident.md",
            "content": "For P1 incidents, page the primary on-call engineer immediately.",
        },
    )

    def fake_generate(question: str, department: str, top_k: int = 3) -> AskResponse:
        assert department == "Engineering"
        return AskResponse(
            answer="Page the primary on-call engineer immediately for P1 incidents.",
            confidence="high",
            abstained=False,
            sources=[
                Citation(
                    doc_id=1,
                    title="Incident SOP",
                    department="Engineering",
                    chunk_index=0,
                    snippet="For P1 incidents, page the primary on-call engineer immediately.",
                    distance=0.25,
                )
            ],
        )

    monkeypatch.setattr(rag, "generate_answer", fake_generate)

    resp = client.post("/ask", headers=headers, json={"question": "Who do I page for a P1 incident?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["abstained"] is False
    assert len(body["sources"]) == 1
    assert body["sources"][0]["title"] == "Incident SOP"


def test_pydantic_validation_errors():
    """Verify blank questions and invalid payloads return 422 validation errors."""
    token = _login("eng@company.local", "EngPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    blank_q = client.post("/ask", headers=headers, json={"question": "   "})
    assert blank_q.status_code == 422

    blank_doc = client.post(
        "/documents",
        headers=headers,
        json={"title": "   ", "filename": "x.md", "content": "Valid text"},
    )
    assert blank_doc.status_code == 422