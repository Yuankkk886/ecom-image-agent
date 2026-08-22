"""长期记忆（跨会话用户偏好）+ 长对话上下文压缩。

- 存储：SQLite memories 表（持久、不设 TTL；Redis 不参与长期记忆，只做会话缓存）
- 抽取：对话结束后用 DeepSeek 抽取"值得长期记住"的用户偏好（过滤一次性指令）
- 去重：新偏好与已有记忆做 embedding 相似度比对，相似合并（只更新最近使用）
- 注入：对话开始前把记忆拼进系统提示（按最近使用排序，最多 INJECT_LIMIT 条）
- 遗忘：用户删除 / 超过 MAX 条按 last_used_at 淘汰
- L2 压缩：长对话超阈值用 DeepSeek 生成摘要（session.summary 内存缓存，可重建）
"""
import json
from datetime import datetime
from typing import List, Optional

import numpy as np

from .. import db
from ..config import settings
from ..services import kb, llm

KINDS = ["风格", "场景", "品牌", "习惯", "反馈"]
MAX_MEMORIES = settings.memory_max
INJECT_LIMIT = 8
DEDUPE_THRESHOLD = 0.88


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _cosine(a: List[float], b: List[float]) -> float:
    va, vb = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


# ---------- 基础 CRUD ----------
def list_memories(user_id: str = "") -> List[dict]:
    with db._lock:
        conn = db._conn()
        try:
            rows = conn.execute(
                "SELECT id, user_id, kind, content, source_session, created_at, updated_at, last_used_at "
                "FROM memories WHERE user_id = ? ORDER BY last_used_at DESC, id DESC",
                (user_id,),
            ).fetchall()
        finally:
            conn.close()
    return [dict(r) for r in rows]


def add_memory(
    kind: str,
    content: str,
    source_session: str = "",
    user_id: str = "",
    vector: Optional[bytes] = None,
) -> dict:
    kind = kind if kind in KINDS else "习惯"
    content = content.strip()
    if not content:
        raise ValueError("记忆内容不能为空")
    now = _now()
    with db._lock:
        conn = db._conn()
        try:
            cur = conn.execute(
                "INSERT INTO memories (user_id, kind, content, source_session, created_at, updated_at, last_used_at, vector) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (user_id, kind, content, source_session, now, now, now, vector),
            )
            # 超过上限按最近使用淘汰最旧
            conn.execute(
                "DELETE FROM memories WHERE id NOT IN ("
                "SELECT id FROM memories WHERE user_id = ? ORDER BY last_used_at DESC, id DESC LIMIT ?"
                ")",
                (user_id, MAX_MEMORIES),
            )
            conn.commit()
            mid = cur.lastrowid
        finally:
            conn.close()
    return {"id": mid, "kind": kind, "content": content}


def delete_memory(memory_id: int, user_id: str = "") -> bool:
    with db._lock:
        conn = db._conn()
        try:
            cur = conn.execute("DELETE FROM memories WHERE id = ? AND user_id = ?", (memory_id, user_id))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def touch_memory(memory_id: int) -> None:
    with db._lock:
        conn = db._conn()
        try:
            conn.execute("UPDATE memories SET last_used_at = ? WHERE id = ?", (_now(), memory_id))
            conn.commit()
        finally:
            conn.close()


def _has_vector(memory_id: int) -> bool:
    with db._lock:
        conn = db._conn()
        try:
            row = conn.execute("SELECT vector FROM memories WHERE id = ?", (memory_id,)).fetchone()
            return bool(row and row["vector"])
        finally:
            conn.close()


def _set_vector(memory_id: int, vec: List[float]) -> None:
    with db._lock:
        conn = db._conn()
        try:
            conn.execute("UPDATE memories SET vector = ? WHERE id = ?", (np.asarray(vec, dtype=np.float32).tobytes(), memory_id))
            conn.commit()
        finally:
            conn.close()


def _load_vectors(user_id: str = "") -> List[tuple]:
    with db._lock:
        conn = db._conn()
        try:
            rows = conn.execute(
                "SELECT id, vector FROM memories WHERE user_id = ? AND vector IS NOT NULL",
                (user_id,),
            ).fetchall()
        finally:
            conn.close()
    return [(r["id"], np.frombuffer(r["vector"], dtype=np.float32)) for r in rows]


async def _backfill_vectors(user_id: str = "") -> None:
    """给缺失向量的记忆补向量（自愈：embedding 瞬时失败后下次检索前补齐）。"""
    mems = list_memories(user_id)
    missing = [m for m in mems if not _has_vector(m["id"])]
    if not missing:
        return
    try:
        vecs = await kb.embed_texts([m["content"] for m in missing])
        for m, v in zip(missing, vecs):
            _set_vector(m["id"], v)
    except Exception:
        pass


async def get_memory_block(query: str = "", user_id: str = "", limit: int = INJECT_LIMIT) -> str:
    """返回注入系统提示的记忆文本。

    - query 非空：向量检索最相关的 top-k（V2）；空：按最近使用排序（V1 兜底）
    - 注入时刷新 last_used_at
    """
    mems = list_memories(user_id)
    if not mems:
        return ""
    if query.strip():
        try:
            await _backfill_vectors(user_id)  # 先补齐缺失向量
            qv = np.asarray((await kb.embed_texts([query.strip()]))[0], dtype=np.float32)
            scored = []
            for mid, vec in _load_vectors(user_id):
                na, nb = float(np.linalg.norm(qv)), float(np.linalg.norm(vec))
                s = float(np.dot(qv, vec) / (na * nb + 1e-9)) if na and nb else 0.0
                scored.append((s, mid))
            scored.sort(key=lambda x: x[0], reverse=True)
            top_ids = [mid for _, mid in scored[:limit]]
            mems = [m for m in mems if m["id"] in top_ids]
            mems.sort(key=lambda m: top_ids.index(m["id"]))
        except Exception:
            mems = mems[:limit]
    else:
        mems = mems[:limit]
    for m in mems:
        touch_memory(m["id"])
    lines = [f"- {m['kind']}：{m['content']}" for m in mems]
    return "【用户长期偏好】\n" + "\n".join(lines)


# ---------- 抽取 + 去重合并 ----------
async def extract_preferences(conversation: str) -> List[dict]:
    """用 DeepSeek 抽取值得长期记住的用户偏好（过滤一次性指令）。"""
    if not conversation.strip():
        return []
    messages = [
        {
            "role": "system",
            "content": (
                "你负责从电商生图 Agent 的对话中提取【值得跨会话长期记住的用户偏好】。"
                "只提取长期偏好：用户偏好的风格、常用场景、常用品牌、出图习惯等。"
                "特别注意用户对生成结果的反馈（如'背景太暗了''换成亮一点的蓝''不喜欢这种风格'），"
                "这类记为 kind=反馈，内容要包含商品/场景+用户好恶，便于下次避免重蹈覆辙。"
                "一次性指令（如'这次换个蓝背景'）不要提取。"
                '只输出 JSON 数组，如 [{"kind": "风格", "content": "用户偏好暖色调"}]，'
                "kind 只能是 风格/场景/品牌/习惯/反馈 之一；没有可提取的内容就输出 []。"
            ),
        },
        {"role": "user", "content": "对话内容：\n" + conversation},
    ]
    try:
        text = llm.chat_completion(messages, temperature=0.2).choices[0].message.content or "[]"
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end == -1:
            return []
        items = json.loads(text[start : end + 1])
        result = []
        for it in items:
            content = str(it.get("content", "")).strip()
            if content:
                result.append({"kind": it.get("kind", "习惯"), "content": content})
        return result
    except Exception:
        return []


async def merge_new_preferences(
    new_items: List[dict],
    source_session: str = "",
    user_id: str = "",
) -> List[dict]:
    """与已有记忆去重合并：embedding 相似度 ≥ 阈值视为重复（刷新最近使用），否则新增。"""
    if not new_items:
        return []
    existing = list_memories(user_id)
    added: List[dict] = []
    new_texts = [it["content"] for it in new_items]
    exist_texts = [m["content"] for m in existing]
    try:
        vecs_new = await kb.embed_texts(new_texts)
        vecs_exist = await kb.embed_texts(exist_texts) if exist_texts else []
    except Exception:
        vecs_new, vecs_exist = None, None

    for idx, it in enumerate(new_items):
        dup = False
        if vecs_new is not None and vecs_exist:
            best, best_i = 0.0, -1
            for j, ve in enumerate(vecs_exist):
                s = _cosine(vecs_new[idx], ve)
                if s > best:
                    best, best_i = s, j
            if best >= DEDUPE_THRESHOLD and best_i >= 0:
                dup = True
                touch_memory(existing[best_i]["id"])
        if not dup:
            vec = None
            if vecs_new is not None:
                vec = np.asarray(vecs_new[idx], dtype=np.float32).tobytes()
            added.append(add_memory(it["kind"], it["content"], source_session, user_id, vector=vec))
    return added


# ---------- L2 长对话摘要 ----------
async def summarize_conversation(messages: List[dict], old_summary: str = "") -> str:
    """把一批消息（可结合旧摘要）压缩成 100 字以内摘要。"""
    texts = []
    if old_summary:
        texts.append(f"（此前摘要）{old_summary}")
    for m in messages:
        role = "用户" if m.get("role") == "user" else ("助手" if m.get("role") == "assistant" else "系统")
        content = m.get("content", "")
        if isinstance(content, str) and content.strip() and not m.get("tool_calls"):
            texts.append(f"{role}: {content[:160]}")
    if not texts:
        return old_summary
    try:
        resp = llm.chat_completion(
            [
                {
                    "role": "system",
                    "content": (
                        "把一段多轮对话压缩成 100 字以内的中文摘要，保留：用户需求、已生成的商品/风格/场景、"
                        "用户偏好与反馈、当前进行到哪一步。不要遗漏关键信息，不要编造。"
                    ),
                },
                {"role": "user", "content": "\n".join(texts[-20:])},
            ],
            temperature=0.3,
        )
        return (resp.choices[0].message.content or "").strip()[:300]
    except Exception:
        return old_summary
