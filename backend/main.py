from contextlib import asynccontextmanager
import json

from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from auth import create_access_token, get_current_user, seed_demo_users, verify_password
from config import settings
from database import Base, SessionLocal, engine, get_db
from models import Document, QueryLog, User
from rag_pipeline import RagPipeline
from schemas import (
    AskRequest,
    AskResponse,
    DeleteResponse,
    DocumentCreate,
    DocumentResponse,
    HealthResponse,
    TokenRequest,
    TokenResponse,
)

rag = RagPipeline()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database tables and seed demo department accounts on startup."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
    yield


app = FastAPI(title="Documentation Helper API", version="1.0.0", lifespan=lifespan)


@app.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Check health of database, ChromaDB, and Ollama."""
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"

    chroma_status, ollama_status = rag.check_health()
    overall = "ok" if db_status == "ok" and chroma_status == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        database=db_status,
        chromadb=chroma_status,
        ollama=ollama_status,
        model=settings.model_name,
    )


@app.post("/auth/token", response_model=TokenResponse)
def login_for_access_token(payload: TokenRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate a user and return a JWT encoding user_id, role, and department."""
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user.id,
        email=user.email,
        department=user.department,
        role=user.role,
    )


@app.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    department: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    """List documents restricted to the authenticated user's department."""
    if department is not None and department != current_user.department and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot access documents outside your department",
        )

    target_dept = department if (department and current_user.role == "admin") else current_user.department
    docs = (
        db.query(Document)
        .filter(Document.department == target_dept)
        .order_by(Document.created_at.desc())
        .all()
    )
    return [DocumentResponse.model_validate(d) for d in docs]


@app.post("/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def create_document(
    payload: DocumentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Create a document in the user's department and index its chunks in ChromaDB."""
    if payload.department and payload.department != current_user.department and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot create documents for another department",
        )

    target_dept = payload.department or current_user.department
    doc = Document(
        title=payload.title,
        filename=payload.filename,
        department=target_dept,
        chunk_count=0,
        owner_id=current_user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    chunk_count = rag.index_document(
        doc_id=doc.id,
        title=doc.title,
        department=doc.department,
        content=payload.content,
    )
    doc.chunk_count = chunk_count
    db.commit()
    db.refresh(doc)
    return DocumentResponse.model_validate(doc)


@app.delete("/documents/{doc_id}", response_model=DeleteResponse)
def delete_document(
    doc_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeleteResponse:
    """Delete a document from SQLAlchemy and ChromaDB if authorized."""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if doc.department != current_user.department and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete documents belonging to another department",
        )

    rag.delete_document_chunks(doc.id)
    db.delete(doc)
    db.commit()
    return DeleteResponse(deleted_id=doc_id, status="deleted")


@app.post("/ask", response_model=AskResponse)
def ask_question(
    payload: AskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AskResponse:
    """Answer a question using RAG restricted to the user's JWT department."""
    try:
        result = rag.generate_answer(
            question=payload.question,
            department=current_user.department,
            top_k=payload.top_k,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    log_entry = QueryLog(
        user_id=current_user.id,
        department=current_user.department,
        question=payload.question,
        answer=result.answer,
        confidence=result.confidence,
        sources_json=json.dumps([s.model_dump() for s in result.sources]),
    )
    db.add(log_entry)
    db.commit()
    return result