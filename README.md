# Documentation Helper

A department-scoped Retrieval-Augmented Generation (RAG) assistant built with **FastAPI**, **Streamlit**, **SQLAlchemy**, **ChromaDB**, **Ollama** (`llama3.2:1b`), and **Docker Compose**. Employees sign in with JWT credentials, manage documents scoped to their department, and ask grounded questions with expandable source citations and confidence/abstention guardrails.

## Architecture & Stack

- **Streamlit Frontend (`frontend/`, port `8501`)**: Provides employee login, department document upload/listing/deletion, and chat with expandable citations.
- **FastAPI Backend (`backend/`, port `8000`)**: Handles JWT authentication, CRUD endpoints, department-filtered retrieval from ChromaDB, prompt generation via Ollama, and SQLAlchemy persistence (`users`, `documents`, `query_logs`).
- **ChromaDB**: Stores chunk embeddings tagged with department metadata so queries remain isolated to the authenticated user's department.
- **Ollama (`llama3.2:1b`, port `11434`)**: Runs local LLM inference inside the Docker Compose stack.
- **Docker Compose & Volumes**: Orchestrates services and persists ChromaDB, Ollama models, and app data across container restarts.

## Architecture Diagram

```text
+-------------------------------------------------------------------+
|                         Host Browser                              |
|                 http://localhost:8501 (Streamlit UI)              |
+-------------------------------------------------------------------+
                                  |
                       HTTP (REST / JSON)
                                  v
+-------------------------------------------------------------------+
|                     Docker Compose Network                        |
|                                                                   |
|  +-----------------------+  HTTP/JSON +     +---------------+  |
|  |       frontend        |  Bearer JWT     |   backend     |  |
|  |  (Streamlit :8501)    | --------------> | (FastAPI :8000|  |
|  |  - Login / Session    |                 |  + RAG logic) |  |
|  |  - Docs CRUD UI       |                 +---------------+  |
|  |  - Chat + Citations   |                   |    |       |  |
|  +-----------------------+                   |    |       |  |
|                               SQLAlchemy/DB  |  Chroma  |  |
|                               (mounted vol)  |  (vol)   |  |
|                                              v    v       |  |
|                                         +--------+        |  |
|                                         |chroma_ |  HTTP  |  |
|                                         |data    | (:11434|  |
|                                         |volume  |        v  |  |
|                                         +--------+  +------+|  |
|                                                     |ollama||  |
|                                                     |(llama||  |
|                                                     |3.2:1b||  |
|                                                     +------+|  |
|                                                         |   |  |
|                                                         v   |  |
|                                                    +---------+|  |
|                                                    |ollama_  ||  |
|                                                    |data vol ||  |
|                                                    +---------+|  |
+-------------------------------------------------------------------+
```

## Project Structure

```text
documentation-helper/
├── docker-compose.yml       # Orchestrates backend, frontend, and Ollama services, ports, and named volumes
├── .env.example             # Template of required environment variables and configuration keys
├── README.md                # Project overview, architecture diagram, setup steps, and demo instructions
├── backend/
│   ├── Dockerfile           # Builds the FastAPI container image and installs backend dependencies
│   ├── requirements.txt     # Python packages for FastAPI, SQLAlchemy, ChromaDB, auth, and testing
│   ├── config.py            # Loads and validates environment settings (JWT secret, DB/Chroma/Ollama URLs)
│   ├── database.py          # Configures the SQLAlchemy engine, session factory, and database initialization
│   ├── models.py            # Defines SQLAlchemy ORM tables (such as users, documents, and query_logs)
│   ├── schemas.py           # Defines Pydantic request/response models and validation rules
│   ├── auth.py              # Handles password hashing, JWT token creation/verification, and department checks
│   ├── rag_pipeline.py      # Chunks/indexes documents in ChromaDB, retrieves department context, and calls Ollama
│   ├── main.py              # FastAPI app entrypoint with health checks, auth, document CRUD, and chat routes
│   └── tests/
│       └── test_api.py      # Automated pytest suite verifying auth, department scoping, citations, and abstention
└── frontend/
    ├── Dockerfile           # Builds the Streamlit container image and installs frontend dependencies
    ├── requirements.txt     # Python packages required by the Streamlit UI (such as streamlit and requests)
    └── app.py               # Streamlit UI for employee sign-in, department document management, and RAG chat
```
## Setup & Run

1. Build and start all services from the project root:
   ```cmd
   docker compose up --build -d
   ```
2. Pull the `llama3.2:1b` model inside the `ollama` container:
   ```cmd
   docker compose exec ollama ollama pull llama3.2:1b
   ```
3. Verify containers and open the UI:
   ```cmd
   docker compose ps
   ```
   - Streamlit UI: `http://localhost:8501`
   - FastAPI Backend: `http://localhost:8000`

## Running Backend Tests

```cmd
docker compose exec -e PYTHONPATH=/app backend pytest -v
```

## Demo Accounts

- Engineering: `eng@company.local` / `EngPass123!`
- HR: `hr@company.local` / `HrPass123!`
- Finance: `finance@company.local` / `FinPass123!`
- Operations: `ops@company.local` / `OpsPass123!`
