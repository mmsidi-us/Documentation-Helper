import chromadb
import httpx

from config import settings
from schemas import AskResponse, Citation


class RagPipeline:
    """Department-scoped RAG pipeline backed by ChromaDB and Ollama."""

    def __init__(self, chroma_path: str | None = None, collection_name: str | None = None) -> None:
        """Initialize persistent ChromaDB client and collection."""
        self.chroma_path = chroma_path or settings.chroma_path
        self.collection_name = collection_name or settings.collection_name
        self.client = chromadb.PersistentClient(path=self.chroma_path)
        self.collection = self.client.get_or_create_collection(name=self.collection_name)

    @staticmethod
    def chunk_text(text: str, chunk_size: int | None = None, overlap: int | None = None) -> list[str]:
        """Split document text into overlapping character/word-friendly chunks."""
        size = chunk_size or settings.chunk_size
        step_overlap = overlap if overlap is not None else settings.chunk_overlap
        normalized = " ".join(text.split())
        if not normalized:
            return []
        if len(normalized) <= size:
            return [normalized]

        chunks: list[str] = []
        start = 0
        stride = max(1, size - step_overlap)
        while start < len(normalized):
            chunk = normalized[start : start + size].strip()
            if chunk:
                chunks.append(chunk)
            if start + size >= len(normalized):
                break
            start += stride
        return chunks

    def index_document(self, doc_id: int, title: str, department: str, content: str) -> int:
        """Chunk a document and store embeddings with department and doc_id metadata."""
        chunks = self.chunk_text(content)
        if not chunks:
            return 0

        ids = [f"doc_{doc_id}_chunk_{idx}" for idx in range(len(chunks))]
        metadatas = [
            {
                "doc_id": doc_id,
                "title": title,
                "department": department,
                "chunk_index": idx,
            }
            for idx in range(len(chunks))
        ]
        self.collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
        return len(chunks)

    def delete_document_chunks(self, doc_id: int) -> None:
        """Remove all ChromaDB chunks belonging to a document ID."""
        self.collection.delete(where={"doc_id": doc_id})

    def retrieve_department_chunks(self, question: str, department: str, top_k: int) -> list[Citation]:
        """Retrieve top chunks strictly filtered by the authenticated user's department."""
        where_filter = {"department": department}
        results = self.collection.query(
            query_texts=[question],
            n_results=top_k,
            where=where_filter,
        )

        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        citations: list[Citation] = []
        for idx, doc_text in enumerate(docs):
            meta = metas[idx] if idx < len(metas) and metas[idx] else {}
            if meta.get("department") != department:
                continue
            dist = float(distances[idx]) if idx < len(distances) and distances[idx] is not None else None
            snippet = doc_text[:280] + ("..." if len(doc_text) > 280 else "")
            citations.append(
                Citation(
                    doc_id=int(meta.get("doc_id", 0)),
                    title=str(meta.get("title", "Untitled")),
                    department=str(meta.get("department", department)),
                    chunk_index=int(meta.get("chunk_index", idx)),
                    snippet=snippet,
                    distance=dist,
                )
            )
        return citations

    @staticmethod
    def _classify_confidence(citations: list[Citation]) -> str:
        """Determine confidence level or abstention from retrieval distances."""
        if not citations:
            return "abstain"
        distances = [c.distance for c in citations if c.distance is not None]
        if not distances:
            return "medium"
        best_distance = min(distances)
        if best_distance > settings.max_distance_threshold:
            return "abstain"
        if best_distance <= 0.85:
            return "high"
        return "medium"

    def generate_answer(self, question: str, department: str, top_k: int = 3) -> AskResponse:
        """Retrieve department-scoped chunks, apply guardrail, and query Ollama."""
        citations = self.retrieve_department_chunks(question=question, department=department, top_k=top_k)
        confidence = self._classify_confidence(citations)

        if confidence == "abstain":
            return AskResponse(
                answer=(
                    f"I do not have enough relevant information in the {department} "
                    "documents to answer this question accurately."
                ),
                confidence="abstain",
                abstained=True,
                sources=[],
            )

        context_blocks = "\n\n".join(
            f"[Source {i + 1}: {c.title} (chunk {c.chunk_index})]\n{c.snippet}"
            for i, c in enumerate(citations)
        )
        system_prompt = (
            "You are Documentation Helper, a concise internal assistant. "
            "Answer ONLY using the provided context chunks. "
            "If the context does not contain the answer, say you do not know. "
            "Do not invent facts or reference outside departments."
        )
        user_prompt = f"Department: {department}\n\nContext:\n{context_blocks}\n\nQuestion: {question}"

        payload = {
            "model": settings.model_name,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            with httpx.Client(timeout=settings.ollama_timeout_seconds) as client:
                response = client.post(f"{settings.ollama_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Ollama generation request failed: {exc}") from exc

        answer_text = (data.get("message") or {}).get("content", "").strip()
        if not answer_text:
            return AskResponse(
                answer="I could not generate a grounded answer from the available context.",
                confidence="abstain",
                abstained=True,
                sources=citations,
            )

        return AskResponse(
            answer=answer_text,
            confidence=confidence,  # type: ignore[arg-type]
            abstained=False,
            sources=citations,
        )

    def check_health(self) -> tuple[str, str]:
        """Return status strings for ChromaDB and Ollama."""
        try:
            self.collection.count()
            chroma_status = "ok"
        except Exception:
            chroma_status = "error"

        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{settings.ollama_url}/api/tags")
                ollama_status = "connected" if resp.status_code == 200 else "unreachable"
        except Exception:
            ollama_status = "unreachable"

        return chroma_status, ollama_status