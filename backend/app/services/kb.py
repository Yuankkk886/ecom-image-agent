"""知识库（RAG）：多库（商品库/品牌视觉规范库/活动库/自定义库）→ 切分 → 向量化 → 检索注入。

- 多库：负责人可自建库；文档归属某个库；检索可按库过滤
- Embedding：阿里云百炼 qwen3.7-text-embedding（OpenAI 兼容接口，1024 维，单次≤16条自动分批）
- 向量存储：SQLite（元数据 + 向量 BLOB），本地轻量方案
- 检索：余弦相似度 + 相关度阈值（默认 0.6 可配置）；低相关不注入
- 多用户预留：kb_libraries.user_id / kb_documents.user_id（登录/权限阶段启用）
"""
import csv
import io
import re
import uuid
from datetime import datetime
from typing import List, Optional

import httpx
import numpy as np

from .. import db
from ..config import settings

EMBED_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
EMBED_MODEL = "qwen3.7-text-embedding"
EMBED_BATCH = 16  # DashScope embedding 单次请求上限 16 条
DEFAULT_THRESHOLD = settings.kb_threshold  # 由 .env 的 KB_THRESHOLD 控制
TOP_K = 5
CHUNK_MAX_CHARS = 400

DEFAULT_LIBRARIES = [
    ("商品库", "商品卖点 / 规格 / 材质 / 适用人群"),
    ("品牌视觉规范库", "品牌主色 / 字体 / 禁用词 / LOGO 规范"),
    ("活动库", "活动主题 / 利益点 / 时间"),
]
DEFAULT_LIBRARY_NAME = "商品库"


# ---------- 库管理 ----------
def ensure_default_libraries() -> None:
    """创建默认 3 个库（幂等）；并把旧的无归属文档迁入商品库。"""
    with db._lock:
        conn = db._conn()
        try:
            created_ids = {}
            for name, desc in DEFAULT_LIBRARIES:
                row = conn.execute("SELECT lib_id FROM kb_libraries WHERE name = ?", (name,)).fetchone()
                if row is None:
                    lib_id = uuid.uuid4().hex
                    conn.execute(
                        "INSERT INTO kb_libraries (lib_id, name, description, created_at, user_id) VALUES (?,?,?,?,?)",
                        (lib_id, name, desc, datetime.now().isoformat(timespec="seconds"), ""),
                    )
                    created_ids[name] = lib_id
                else:
                    created_ids[name] = row["lib_id"]
            # 旧数据迁移：无归属文档 -> 商品库
            goods_id = created_ids[DEFAULT_LIBRARY_NAME]
            conn.execute("UPDATE kb_documents SET library_id = ? WHERE library_id = ''", (goods_id,))
            conn.commit()
        finally:
            conn.close()


def get_library_id(name: str) -> Optional[str]:
    with db._lock:
        conn = db._conn()
        try:
            row = conn.execute("SELECT lib_id FROM kb_libraries WHERE name = ?", (name,)).fetchone()
            return row["lib_id"] if row else None
        finally:
            conn.close()


def create_library(name: str, description: str = "") -> dict:
    name = name.strip()
    if not name:
        raise ValueError("库名称不能为空")
    with db._lock:
        conn = db._conn()
        try:
            if conn.execute("SELECT 1 FROM kb_libraries WHERE name = ?", (name,)).fetchone():
                raise ValueError(f"知识库「{name}」已存在")
            lib_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO kb_libraries (lib_id, name, description, created_at, user_id) VALUES (?,?,?,?,?)",
                (lib_id, name, description, datetime.now().isoformat(timespec="seconds"), ""),
            )
            conn.commit()
        finally:
            conn.close()
    return {"lib_id": lib_id, "name": name, "description": description}


def list_libraries() -> List[dict]:
    with db._lock:
        conn = db._conn()
        try:
            rows = conn.execute(
                "SELECT l.lib_id, l.name, l.description, l.created_at, "
                "(SELECT COUNT(*) FROM kb_documents d WHERE d.library_id = l.lib_id) AS doc_count "
                "FROM kb_libraries l ORDER BY l.created_at"
            ).fetchall()
        finally:
            conn.close()
    return [dict(r) for r in rows]


def delete_library(lib_id: str) -> bool:
    """删除库及其下所有文档、向量。"""
    with db._lock:
        conn = db._conn()
        try:
            doc_ids = [r["doc_id"] for r in conn.execute("SELECT doc_id FROM kb_documents WHERE library_id = ?", (lib_id,)).fetchall()]
            cur = conn.execute("DELETE FROM kb_libraries WHERE lib_id = ?", (lib_id,))
            if cur.rowcount == 0:
                return False
            for doc_id in doc_ids:
                conn.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM kb_documents WHERE library_id = ?", (lib_id,))
            conn.commit()
            return True
        finally:
            conn.close()


# ---------- Embedding ----------
async def embed_texts(texts: List[str]) -> List[List[float]]:
    """批量向量化（OpenAI 兼容接口）。单次请求上限 16 条，自动分批。"""
    if not settings.image_api_key:
        raise RuntimeError("未配置 IMAGE_API_KEY，无法使用 Embedding")
    if not texts:
        return []
    headers = {
        "Authorization": f"Bearer {settings.image_api_key}",
        "Content-Type": "application/json",
    }
    result: List[List[float]] = []
    async with httpx.AsyncClient(timeout=120) as client:
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i : i + EMBED_BATCH]
            payload = {"model": EMBED_MODEL, "input": batch}
            resp = await client.post(EMBED_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            items = sorted(data.get("data", []), key=lambda x: x.get("index", 0))
            result.extend(item["embedding"] for item in items)
    return result


# ---------- 文本处理 ----------
def extract_text(filename: str, data: bytes) -> str:
    """按文件类型提取文本。当前支持 txt/md/csv；PDF/Excel 后续接入。"""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = data.decode("utf-8", errors="replace").lstrip("\ufeff")
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return ""
        header = rows[0]
        lines = []
        for row in rows[1:]:
            if any(cell.strip() for cell in row):
                pairs = [f"{h}:{v}" for h, v in zip(header, row) if v and v.strip()]
                if pairs:
                    lines.append("，".join(pairs))
        return "\n".join(lines)
    return data.decode("utf-8", errors="replace").lstrip("\ufeff")


def chunk_text(text: str, max_chars: int = CHUNK_MAX_CHARS) -> List[str]:
    """按段落切分，超长段落再按句子切，避免把不同商品混在一个 chunk。"""
    text = text.replace("\r\n", "\n")
    blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
    if len(blocks) <= 1:
        blocks = [b.strip() for b in text.split("\n") if b.strip()]
    chunks: List[str] = []
    for block in blocks:
        if len(block) <= max_chars:
            chunks.append(block)
            continue
        parts = re.split(r"(?<=[。！？；.!?])", block)
        cur = ""
        for part in parts:
            if cur and len(cur) + len(part) > max_chars:
                chunks.append(cur)
                cur = part
            else:
                cur += part
        if cur:
            chunks.append(cur)
    return [c for c in chunks if c]


# ---------- 向量存储（SQLite + numpy） ----------
def _vec_to_blob(vec: List[float]) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def _blob_to_vec(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


async def add_document(name: str, data: bytes, library_id: str) -> dict:
    """上传文档到指定库：提取文本 → 切分 → 向量化 → 入库。"""
    with db._lock:
        conn = db._conn()
        try:
            lib = conn.execute("SELECT name FROM kb_libraries WHERE lib_id = ?", (library_id,)).fetchone()
        finally:
            conn.close()
    if lib is None:
        raise ValueError("指定的知识库不存在")
    text = extract_text(name, data)
    if not text.strip():
        raise ValueError("未能从文件中提取到有效文本，请检查内容（当前支持 txt / md / csv）")
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("文本切分为空")
    vecs = await embed_texts(chunks)
    if len(vecs) != len(chunks):
        raise RuntimeError("向量化数量与分片不一致，请重试")
    doc_id = uuid.uuid4().hex
    created = datetime.now().isoformat(timespec="seconds")
    with db._lock:
        conn = db._conn()
        try:
            conn.execute(
                "INSERT INTO kb_documents (doc_id, name, doc_type, status, chunk_count, user_id, created_at, library_id) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (doc_id, name, "text", "ready", len(chunks), "", created, library_id),
            )
            conn.executemany(
                "INSERT INTO kb_chunks (doc_id, content, vector) VALUES (?,?,?)",
                [(doc_id, c, _vec_to_blob(v)) for c, v in zip(chunks, vecs)],
            )
            conn.commit()
        finally:
            conn.close()
    return {"doc_id": doc_id, "name": name, "chunk_count": len(chunks), "library_id": library_id}


def list_documents(library_id: Optional[str] = None) -> List[dict]:
    with db._lock:
        conn = db._conn()
        try:
            sql = ("SELECT d.doc_id, d.name, d.doc_type, d.status, d.chunk_count, d.user_id, d.created_at, "
                   "d.library_id, l.name AS library_name "
                   "FROM kb_documents d JOIN kb_libraries l ON d.library_id = l.lib_id")
            args = ()
            if library_id:
                sql += " WHERE d.library_id = ?"
                args = (library_id,)
            sql += " ORDER BY d.created_at DESC"
            rows = conn.execute(sql, args).fetchall()
        finally:
            conn.close()
    return [dict(r) for r in rows]


def delete_document(doc_id: str) -> bool:
    with db._lock:
        conn = db._conn()
        try:
            cur = conn.execute("DELETE FROM kb_documents WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def _load_all(library_id: Optional[str] = None) -> List[dict]:
    with db._lock:
        conn = db._conn()
        try:
            sql = ("SELECT c.doc_id, c.content, c.vector, d.name AS doc_name, d.library_id, l.name AS library_name "
                   "FROM kb_chunks c "
                   "JOIN kb_documents d ON c.doc_id = d.doc_id "
                   "JOIN kb_libraries l ON d.library_id = l.lib_id")
            args = ()
            if library_id:
                sql += " WHERE d.library_id = ?"
                args = (library_id,)
            rows = conn.execute(sql, args).fetchall()
        finally:
            conn.close()
    return [dict(r) for r in rows]


async def search(
    query: str,
    top_k: int = TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
    library: Optional[str] = None,
) -> dict:
    """语义检索：可按库过滤；返回 top_k 片段 + 相关度 + 命中的库名。

    library: 库名称（如 商品库）或 None（全部库）。
    """
    searched_name = library or "全部"
    lib_id = get_library_id(library) if library else None
    rows = _load_all(lib_id)
    if not rows:
        return {
            "matched": False, "hits": [], "threshold": threshold,
            "library": searched_name,
            "message": f"「{searched_name}」为空，请先上传资料" if library else "知识库为空，请先上传资料",
        }
    qvec = np.asarray((await embed_texts([query]))[0], dtype=np.float32)
    scored = []
    for r in rows:
        v = _blob_to_vec(r["vector"])
        score = _cosine(qvec, v)
        scored.append({
            "content": r["content"],
            "doc_id": r["doc_id"],
            "doc_name": r["doc_name"],
            "library": r["library_name"],
            "score": round(score, 4),
        })
    scored.sort(key=lambda x: x["score"], reverse=True)
    hits = scored[:top_k]
    matched = bool(hits and hits[0]["score"] >= threshold)
    if matched:
        message = ""
    elif library:
        message = f"「{library}」未找到相关度 ≥ {threshold} 的知识内容（本次按用户提供的信息生成，可请负责人补充该库资料）"
    else:
        message = f"未找到相关度 ≥ {threshold} 的知识内容（本次按用户提供的信息生成）"
    return {"matched": matched, "hits": hits, "threshold": threshold, "library": searched_name, "message": message}
