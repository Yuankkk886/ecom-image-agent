"""FastAPI 入口。"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from . import store
from .config import settings
from .db import init_db as init_sqlite
from .services import kb
from .storage import init_dirs

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

init_dirs()
init_sqlite()
kb.ensure_default_libraries()  # 默认 3 个知识库 + 旧数据迁移

# 企业级：Redis 可用时，把 SQLite 旧会话迁移过去（幂等）
if settings.storage_backend == "redis":
    try:
        moved = store.migrate_sqlite_to_redis()
        if moved:
            print(f"[store] 已从 SQLite 迁移 {moved} 个旧会话到 Redis")
    except Exception:
        pass


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
