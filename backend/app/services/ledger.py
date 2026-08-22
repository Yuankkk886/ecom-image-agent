"""事件账本（L1 Raw Event / Ledger）：只追加、不修改的原始流水。

- 记录：用户消息、工具调用、图片生成、质检结果、重新生成等
- 特性：不可变（只 INSERT）、带时间戳，可回放审计；上层记忆/视图都可从它重建
- 存储：SQLite events 表（持久）
"""
import json
from datetime import datetime
from typing import List, Optional

from .. import db


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def append_event(session_id: str, event_type: str, payload: dict, user_id: str = "") -> None:
    with db._lock:
        conn = db._conn()
        try:
            conn.execute(
                "INSERT INTO events (user_id, session_id, event_type, payload, created_at) VALUES (?,?,?,?,?)",
                (user_id, session_id, event_type, json.dumps(payload, ensure_ascii=False), _now()),
            )
            conn.commit()
        finally:
            conn.close()


def list_events(session_id: Optional[str] = None, limit: int = 100, user_id: str = "") -> List[dict]:
    with db._lock:
        conn = db._conn()
        try:
            if session_id:
                rows = conn.execute(
                    "SELECT id, session_id, event_type, payload, created_at FROM events "
                    "WHERE user_id = ? AND session_id = ? ORDER BY id DESC LIMIT ?",
                    (user_id, session_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, session_id, event_type, payload, created_at FROM events "
                    "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
        finally:
            conn.close()
    result = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d["payload"])
        except Exception:
            pass
        result.append(d)
    return result
