import os

import httpx
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8000")

st.set_page_config(page_title="Documentation Helper", layout="wide")


def _headers() -> dict[str, str]:
    """Build Authorization header from session JWT token."""
    token = st.session_state.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _init_state() -> None:
    """Initialize Streamlit session state keys."""
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("user_info", None)
    st.session_state.setdefault("messages", [])


_init_state()

# Sidebar: Health & Auth Status
with st.sidebar:
    st.title("Documentation Helper")
    try:
        health = httpx.get(f"{BACKEND_URL}/health", timeout=5.0).json()
        st.success(f"API: {health.get('status', 'unknown')}")
        st.caption(
            f"DB: {health.get('database')} | Chroma: {health.get('chromadb')} | "
            f"Ollama: {health.get('ollama')} ({health.get('model')})"
        )
    except Exception:
        st.error("API unreachable")

    if st.session_state["user_info"]:
        info = st.session_state["user_info"]
        st.divider()
        st.write(f"**User:** {info['email']}")
        st.write(f"**Department:** `{info['department']}`")
        if st.button("Log Out", use_container_width=True):
            st.session_state["token"] = None
            st.session_state["user_info"] = None
            st.session_state["messages"] = []
            st.rerun()

# Login View if Unauthenticated
if not st.session_state["token"]:
    st.header("Employee Sign In")
    st.caption("Demo accounts: `eng@company.local` / `EngPass123!`, `hr@company.local` / `HrPass123!`, `finance@company.local` / `FinPass123!`, `ops@company.local` / `OpsPass123!`")

    with st.form("login_form"):
        email = st.text_input("Work Email", value="eng@company.local")
        password = st.text_input("Password", type="password", value="EngPass123!")
        submitted = st.form_submit_button("Sign In")

    if submitted:
        try:
            resp = httpx.post(
                f"{BACKEND_URL}/auth/token",
                json={"email": email, "password": password},
                timeout=10.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                st.session_state["token"] = data["access_token"]
                st.session_state["user_info"] = data
                st.session_state["messages"] = []
                st.rerun()
            else:
                st.error(resp.json().get("detail", "Login failed"))
        except Exception as exc:
            st.error(f"Could not connect to backend: {exc}")
    st.stop()

# Main Authenticated Workspace
dept = st.session_state["user_info"]["department"]
tab_chat, tab_docs = st.tabs([f"{dept} Assistant Chat", f"{dept} Documents"])

with tab_chat:
    st.subheader(f"Ask {dept} Documentation")

    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and msg.get("confidence"):
                st.caption(f"Confidence: **{msg['confidence']}**")
                for src in msg.get("sources", []):
                    with st.expander(f"Source: {src['title']} (chunk {src['chunk_index']})"):
                        st.write(src["snippet"])

    prompt = st.chat_input(f"Ask a question about {dept} docs...")
    if prompt:
        st.session_state["messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Retrieving department context and generating answer..."):
                try:
                    resp = httpx.post(
                        f"{BACKEND_URL}/ask",
                        headers=_headers(),
                        json={"question": prompt, "top_k": 3},
                        timeout=120.0,
                    )
                    if resp.status_code == 200:
                        payload = resp.json()
                        answer = payload["answer"]
                        confidence = payload["confidence"]
                        sources = payload.get("sources", [])
                        st.markdown(answer)
                        st.caption(f"Confidence: **{confidence}**")
                        for src in sources:
                            with st.expander(f"Source: {src['title']} (chunk {src['chunk_index']})"):
                                st.write(src["snippet"])
                        st.session_state["messages"].append(
                            {
                                "role": "assistant",
                                "content": answer,
                                "confidence": confidence,
                                "sources": sources,
                            }
                        )
                    else:
                        err = resp.json().get("detail", "Request failed")
                        st.error(err)
                except Exception as exc:
                    st.error(f"Error querying assistant: {exc}")

with tab_docs:
    st.subheader(f"Manage {dept} Documents")

    with st.form("upload_doc_form", clear_on_submit=True):
        title = st.text_input("Document Title")
        filename = st.text_input("Filename", value="runbook.md")
        uploaded_file = st.file_uploader("Or upload a .md / .txt file", type=["md", "txt"])
        content = st.text_area("Document Content", height=160)
        create_btn = st.form_submit_button("Upload & Index Document")

    if create_btn:
        file_text = ""
        resolved_filename = filename
        if uploaded_file is not None:
            file_text = uploaded_file.getvalue().decode("utf-8", errors="replace")
            resolved_filename = uploaded_file.name
        final_content = file_text.strip() or content.strip()
        final_title = title.strip() or resolved_filename

        if not final_content:
            st.warning("Provide document content or upload a .md/.txt file.")
        else:
            resp = httpx.post(
                f"{BACKEND_URL}/documents",
                headers=_headers(),
                json={
                    "title": final_title,
                    "filename": resolved_filename,
                    "content": final_content,
                },
                timeout=30.0,
            )
            if resp.status_code == 201:
                st.success("Document indexed in your department.")
                st.rerun()
            else:
                st.error(resp.json().get("detail", "Failed to upload document"))

    st.divider()
    try:
        docs_resp = httpx.get(f"{BACKEND_URL}/documents", headers=_headers(), timeout=10.0)
        if docs_resp.status_code == 200:
            docs = docs_resp.json()
            if not docs:
                st.info(f"No documents indexed for {dept} yet.")
            for doc in docs:
                col1, col2 = st.columns([5, 1])
                with col1:
                    st.markdown(f"**{doc['title']}** (`{doc['filename']}`) — *{doc['chunks_count'] if 'chunks_count' in doc else doc['chunk_count']} chunks*")
                with col2:
                    if st.button("Delete", key=f"del_{doc['id']}"):
                        del_resp = httpx.delete(
                            f"{BACKEND_URL}/documents/{doc['id']}",
                            headers=_headers(),
                            timeout=15.0,
                        )
                        if del_resp.status_code == 200:
                            st.rerun()
                        else:
                            st.error(del_resp.json().get("detail", "Delete failed"))
    except Exception as exc:
        st.error(f"Could not load documents: {exc}")