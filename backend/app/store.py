"""统一存储后端：Redis 优先，SQLite 兜底（会话 / 任务 / 预留知识库）。

- STORAGE_BACKEND=redis 且 Redis 可用 -> 用 Redis（企业级：多实例共享、TTL）
- Redis 不可用 / STORAGE_BACKEND=sqlite -> 自动回退 SQLite（本地演示）
"""
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from .config import settings
from .db import _derive_snippet, _derive_title

SESSION_TTL = 60 * 60 * 24 * 7  # 会话 7 天
TASK_TTL = 60 * 60 * 24         # 任务 1 天

_redis = None


def get_redis():
    global _redis
    if _redis is None:
        import redis as redis_lib
        _redis = redis_lib.Redis.from_url(settings.redis_url, decode_responses=True, protocol=2)
    return _redis


def redis_ready() -> bool:
    try:
        return bool(get_redis().ping())
    except Exception:
        return False


def use_redis() -> bool:
    return settings.storage_backend == "redis" and redis_ready()


# ---------- 会话 ----------
def save_session(session_id: str, product_path: Optional[str], messages: List[dict], images: List[str]) -> None:
    if use_redis():
        payload = {
            "product_path": product_path,
            "messages": messages,
            "images": images,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        get_redis().set(f"session:{session_id}", json.dumps(payload, ensure_ascii=False), ex=SESSION_TTL)
    else:
        from . import db
        db.save_session(session_id, product_path, messages, images)


def load_session(session_id: str) -> Optional[Dict[str, Any]]:
    if use_redis():
        data = get_redis().get(f"session:{session_id}")
        if data is None:
            return None
        obj = json.loads(data)
        return {
            "product_path": obj.get("product_path"),
            "messages": obj.get("messages", []),
            "images": obj.get("images", []),
        }
    from . import db
    return db.load_session(session_id)


def delete_session(session_id: str) -> Optional[Dict[str, Any]]:
    """删除会话，返回 {product_path, images} 供清理文件；不存在返回 None。"""
    if use_redis():
        data = get_redis().get(f"session:{session_id}")
        if data is None:
            return None
        get_redis().delete(f"session:{session_id}")
        obj = json.loads(data)
        return {"product_path": obj.get("product_path"), "images": obj.get("images", [])}
    from . import db
    return db.delete_session(session_id)


def list_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    if use_redis():
        rows = []
        r = get_redis()
        for key in r.keys("session:*"):
            data = r.get(key)
            if not data:
                continue
            obj = json.loads(data)
            messages = obj.get("messages", [])
            rows.append({
                "session_id": key.split(":", 1)[1],
                "title": _derive_title(messages),
                "snippet": _derive_snippet(messages),
                "updated_at": obj.get("updated_at", ""),
                "image_count": len(obj.get("images", [])),
            })
        rows.sort(key=lambda x: x["updated_at"], reverse=True)
        return rows[:limit]
    from . import db
    return db.list_sessions(limit)


def get_session_data(session_id: str) -> Optional[Dict[str, Any]]:
    if use_redis():
        data = get_redis().get(f"session:{session_id}")
        if not data:
            return None
        obj = json.loads(data)
        messages = obj.get("messages", [])
        display = []
        for m in messages:
            role = m.get("role")
            if role not in ("user", "assistant"):
                continue
            if role == "assistant" and m.get("tool_calls"):
                continue
            content = m.get("content", "")
            if role == "user" and content.startswith("[用户已上传一张商品图] "):
                content = content[len("[用户已上传一张商品图] "):]
            display.append({"role": role, "content": content, "images": m.get("images", []), "reviews": m.get("reviews", [])})
        return {
            "session_id": session_id,
            "messages": display,
            "images": obj.get("images", []),
            "product_uploaded": bool(obj.get("product_path")),
        }
    from . import db
    return db.get_session_data(session_id)


def migrate_sqlite_to_redis() -> int:
    """把 SQLite 里的旧会话一次性迁移到 Redis（保留旧数据，不删除 SQLite）。"""
    if not use_redis():
        return 0
    from . import db
    r = get_redis()
    moved = 0
    for meta in db.list_sessions(1000):
        sid = meta["session_id"]
        if r.exists(f"session:{sid}"):
            continue
        row = db.load_session(sid)
        if row is None:
            continue
        payload = {
            "product_path": row["product_path"],
            "messages": row["messages"],
            "images": row["images"],
            "updated_at": meta["updated_at"],
        }
        r.set(f"session:{sid}", json.dumps(payload, ensure_ascii=False), ex=SESSION_TTL)
        moved += 1
    return moved
