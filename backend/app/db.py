"""SQLite 会话持久化：对话历史 + 商品图 + 生成记录。

内存 SessionStore 负责加速，这里负责落盘；后端重启后按 session_id 重新加载。
TODO: 多用户/高并发场景可换 PostgreSQL / Redis。
"""
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_DIR = Path("data")
DB_PATH = DB_DIR / "sessions.db"
_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = _conn()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id   TEXT PRIMARY KEY,
                    product_path TEXT,
                    messages     TEXT NOT NULL,
                    images       TEXT NOT NULL,
                    updated_at   TEXT NOT NULL
                )
                """
            )
            # 知识库（RAG）：文档元数据 + 分片向量
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_documents (
                    doc_id      TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    doc_type    TEXT NOT NULL,
                    status      TEXT NOT NULL DEFAULT 'ready',
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    user_id     TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_chunks (
                    id      INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id  TEXT NOT NULL,
                    content TEXT NOT NULL,
                    vector  BLOB NOT NULL
                )
                """
            )
            # 知识库（多库）：一级目录，负责人可自建
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_libraries (
                    lib_id      TEXT PRIMARY KEY,
                    name        TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL,
                    user_id     TEXT NOT NULL DEFAULT ''
                )
                """
            )
            # 知识库模板：管理员可为每个库维护上传模板
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_templates (
                    lib_id       TEXT PRIMARY KEY,
                    filename     TEXT NOT NULL,
                    content      TEXT NOT NULL,
                    content_type TEXT NOT NULL DEFAULT 'text/csv; charset=utf-8',
                    updated_by   TEXT NOT NULL DEFAULT '',
                    updated_at   TEXT NOT NULL
                )
                """
            )
            # kb_documents 加 library_id（幂等；旧数据迁移见 kb.ensure_default_libraries）
            kbcols = [r[1] for r in conn.execute("PRAGMA table_info(kb_documents)").fetchall()]
            if "library_id" not in kbcols:
                conn.execute("ALTER TABLE kb_documents ADD COLUMN library_id TEXT NOT NULL DEFAULT ''")
            # 长期记忆（跨会话用户偏好/情景反馈）：SQLite 持久落盘，不设 TTL
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id        TEXT NOT NULL DEFAULT '',
                    kind           TEXT NOT NULL,
                    content        TEXT NOT NULL,
                    source_session TEXT NOT NULL DEFAULT '',
                    created_at     TEXT NOT NULL,
                    updated_at     TEXT NOT NULL,
                    last_used_at   TEXT NOT NULL
                )
                """
            )
            # 事件账本（L1）：只追加、不修改的原始流水，支持审计回放
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id    TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    event_type TEXT NOT NULL,
                    payload    TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            # memories 加向量列（V2 记忆检索）：幂等
            mcols = [r[1] for r in conn.execute("PRAGMA table_info(memories)").fetchall()]
            if "vector" not in mcols:
                conn.execute("ALTER TABLE memories ADD COLUMN vector BLOB")
            # 预留多用户：sessions 表幂等加 user_id（登录/权限阶段启用）
            cols = [r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
            if "user_id" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
            # 长对话摘要缓存（L2 上下文压缩）：幂等加列
            if "summary" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
            conn.commit()
        finally:
            conn.close()


def load_session(session_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        conn = _conn()
        try:
            row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        finally:
            conn.close()
    if row is None:
        return None
    return {
        "product_path": row["product_path"],
        "messages": json.loads(row["messages"]),
        "images": json.loads(row["images"]),
    }


def save_session(
    session_id: str,
    product_path: Optional[str],
    messages: List[dict],
    images: List[str],
) -> None:
    with _lock:
        conn = _conn()
        try:
            conn.execute(
                """
                INSERT INTO sessions (session_id, product_path, messages, images, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    product_path = excluded.product_path,
                    messages     = excluded.messages,
                    images       = excluded.images,
                    updated_at   = excluded.updated_at
                """,
                (
                    session_id,
                    product_path,
                    json.dumps(messages, ensure_ascii=False),
                    json.dumps(images),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def list_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    """列出会话元信息（按更新时间倒序），用于侧边栏。"""
    with _lock:
        conn = _conn()
        try:
            rows = conn.execute(
                "SELECT session_id, messages, images, updated_at FROM sessions ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            conn.close()

    result = []
    for row in rows:
        messages = json.loads(row["messages"])
        images = json.loads(row["images"])
        result.append({
            "session_id": row["session_id"],
            "title": _derive_title(messages),
            "snippet": _derive_snippet(messages),
            "updated_at": row["updated_at"],
            "image_count": len(images),
        })
    return result


def get_session_data(session_id: str) -> Optional[Dict[str, Any]]:
    """读取单个会话的展示数据（只含 user/assistant 消息，去掉工具调用记录）。"""
    with _lock:
        conn = _conn()
        try:
            row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        finally:
            conn.close()
    if row is None:
        return None

    messages = json.loads(row["messages"])
    display: List[dict] = []
    for m in messages:
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        if role == "assistant" and m.get("tool_calls"):
            continue  # 中间的工具调用记录不展示
        content = m.get("content", "")
        if role == "user" and content.startswith("[用户已上传一张商品图] "):
            content = content[len("[用户已上传一张商品图] "):]
        display.append({"role": role, "content": content, "images": m.get("images", []), "reviews": m.get("reviews", [])})

    return {
        "session_id": session_id,
        "messages": display,
        "images": json.loads(row["images"]),
        "product_uploaded": bool(row["product_path"]),
    }


def _derive_title(messages: List[dict]) -> str:
    for m in messages:
        if m.get("role") == "user":
            t = (m.get("content") or "").replace("[用户已上传一张商品图] ", "").strip()
            return t if len(t) <= 20 else t[:20] + "…"
    return "新对话"


def _derive_snippet(messages: List[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "assistant" and not m.get("tool_calls"):
            t = (m.get("content") or "").strip().replace("\n", " ")
            return t if len(t) <= 36 else t[:36] + "…"
    return "等待回复…"


def delete_session(session_id: str) -> Optional[Dict[str, Any]]:
    """删除会话记录，返回删除前的 product_path 与 images（用于清理关联文件）。"""
    with _lock:
        conn = _conn()
        try:
            row = conn.execute(
                "SELECT product_path, images FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            conn.commit()
        finally:
            conn.close()
    return {"product_path": row["product_path"], "images": json.loads(row["images"])}
