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
## Setup & Run

1. Create `.env` from `.env.example` if needed:
   ```cmd
   copy .env.example .env
   ```
2. Build and start all services from the project root:
   ```cmd
   docker compose up --build -d
   ```
3. Pull the `llama3.2:1b` model inside the `ollama` container:
   ```cmd
   docker compose exec ollama ollama pull llama3.2:1b
   ```
4. Verify containers and open the UI:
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
