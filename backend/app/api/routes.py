"""HTTP 接口：上传 / 发起生图 / 查询任务 / 取图。"""
import asyncio
import uuid
from datetime import datetime
from urllib.parse import quote

import httpx

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pathlib import Path

from fastapi.responses import FileResponse

from .. import store
from ..auth import AuthUser, authenticate, clear_session_cookie, get_current_user, require_admin, require_user, set_session_cookie
from ..config import settings
from ..agent.agent import regenerate as agent_regenerate
from ..agent.agent import run_chat, session_store
from ..agent.orchestrator import run_change_background, run_generation, task_store
from ..schemas import GenerateResponse, KbTemplateUpdate, TaskResult
from ..services.asr import transcribe
from ..services import kb, ledger, llm, memory, model_registry
from ..storage import OUTPUT_DIR, UPLOAD_DIR, save_upload

public_router = APIRouter(prefix="/api")
router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
admin_router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


@public_router.post("/auth/login")
async def auth_login(
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
) -> dict:
    user = authenticate(username.strip(), password)
    if user is None:
        raise HTTPException(401, "用户名或密码错误")
    set_session_cookie(response, user)
    return user.model_dump()


@public_router.get("/auth/me")
async def auth_me(user: AuthUser | None = Depends(get_current_user)) -> dict:
    if user is None:
        raise HTTPException(401, "未登录")
    return user.model_dump()


@public_router.post("/auth/logout")
async def auth_logout(response: Response) -> dict:
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/models")
async def list_models() -> dict:
    """返回可用 LLM 模型目录与生图模型配置（不返回任何密钥）。"""
    return model_registry.models_payload()


@router.post("/generate", response_model=GenerateResponse)
async def generate(
    file: UploadFile = File(...),
    product_desc: str = Form(""),
    requirement: str = Form(""),
    style: str = Form("电商白底图"),
    count: int = Form(1),
) -> GenerateResponse:
    """上传商品图并发起生图任务，立即返回 task_id。"""
    path = save_upload(file)
    task_id = uuid.uuid4().hex
    await task_store.create(task_id, {"product_path": str(path)})
    # 骨架版用 asyncio 后台执行；生产环境建议换任务队列（如 Celery / RQ）
    asyncio.create_task(
        run_generation(task_id, path, product_desc, requirement, style, count)
    )
    return GenerateResponse(task_id=task_id)


@router.get("/tasks/{task_id}", response_model=TaskResult)
async def get_task(task_id: str) -> TaskResult:
    task = await task_store.get(task_id)
    if task is None:
        return TaskResult(task_id=task_id, status="not_found")
    return TaskResult(
        task_id=task_id,
        status=task["status"],
        message=task.get("message"),
        images=task.get("images", []),
    )


@router.get("/tasks", response_model=list[TaskResult])
async def list_tasks(limit: int = 10) -> list[TaskResult]:
    """最近任务列表（骨架版；TODO: 换数据库后支持分页）。"""
    tasks = await task_store.recent(limit)
    return [
        TaskResult(task_id=t["task_id"], status=t["status"], message=t.get("message"), images=t.get("images", []))
        for t in tasks
    ]


@router.post("/change-bg", response_model=GenerateResponse)
async def change_bg(
    file: UploadFile = File(...),
    scene: str = Form(""),
    style: str = Form(""),
    count: int = Form(1),
) -> GenerateResponse:
    """上传商品图，保留商品原样替换背景/场景。"""
    path = save_upload(file)
    task_id = uuid.uuid4().hex
    await task_store.create(task_id, {"product_path": str(path)})
    asyncio.create_task(run_change_background(task_id, path, scene, style, count))
    return GenerateResponse(task_id=task_id)


@router.get("/sessions", response_model=list[dict])
async def list_sessions(limit: int = 50) -> list[dict]:
    """会话列表（侧边栏用），按更新时间倒序。"""
    return store.list_sessions(limit)


@router.get("/sessions/{session_id}", response_model=dict)
async def get_session(session_id: str) -> dict:
    """单个会话详情（恢复对话 UI 用）。"""
    data = store.get_session_data(session_id)
    if data is None:
        return {"session_id": session_id, "messages": [], "images": [], "product_uploaded": False}
    return data




def _safe_unlink(path) -> None:
    """只在项目 uploads/outputs 目录内删除单文件，避免误删。"""
    try:
        p = Path(path).resolve()
        allowed = (Path(UPLOAD_DIR).resolve(), Path(OUTPUT_DIR).resolve())
        if not any(str(p).startswith(str(b) + chr(92)) or str(p).startswith(str(b) + "/") for b in allowed):
            return
        if p.is_file():
            p.unlink()
    except Exception:
        pass


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    """删除会话：数据库记录 + 内存缓存 + 关联的商品图/生成图片文件。"""
    data = store.delete_session(session_id)
    if data is None:
        return {"ok": False, "message": "会话不存在"}

    session_store.remove(session_id)

    if data.get("product_path"):
        _safe_unlink(data["product_path"])
    for url in data.get("images", []):
        fname = url.rsplit("/", 1)[-1]
        _safe_unlink(Path(OUTPUT_DIR) / fname)

    return {"ok": True}


@router.post("/regenerate")
async def regenerate(session_id: str = Form(...)) -> dict:
    """手动重试：重放该会话最后一次生图/换背景，并重新质检。"""
    return await agent_regenerate(session_id)


@router.post("/chat")
async def chat(
    message: str = Form(...),
    session_id: str = Form(""),
    model_id: str = Form(""),
    file: UploadFile = File(None),
) -> dict:
    """L2 Agent 对话：按 model_id 选择供应商/模型，理解意图并调用工具。"""
    if not session_id:
        session_id = uuid.uuid4().hex
    product_bytes = file.file.read() if file is not None else None
    try:
        with llm.use_model(model_id or None) as selected:
            result = await run_chat(session_id, message, product_bytes)
        result["model"] = {
            "id": selected.id,
            "provider_label": selected.provider_label,
            "model": selected.model,
        }
        return result
    except model_registry.ModelConfigError as exc:
        raise HTTPException(400, str(exc)) from exc
    except llm.LLMServiceError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/describe")
async def describe(file: UploadFile = File(...)) -> dict:
    """用视觉模型识别上传的商品图，返回描述。"""
    path = save_upload(file)
    try:
        description = await llm.describe_product(path.read_bytes())
        return {"description": description}
    except model_registry.ModelConfigError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300] if exc.response is not None else str(exc)
        raise HTTPException(502, f"百炼视觉识别调用失败：{detail}") from exc


@router.post("/asr")
async def asr_route(
    file: UploadFile = File(...),
    fmt: str = Form("wav"),
    sample_rate: int = Form(16000),
) -> dict:
    """语音转文字：接收前端录制的音频（wav/mp3/opus），返回转写文本与时长（秒）。"""
    audio = await file.read()
    try:
        result = await transcribe(audio, fmt=fmt, sample_rate=sample_rate)
    except ValueError as e:
        raise HTTPException(413, str(e))
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:300] if e.response is not None else str(e)
        if "HAVE_NO_WORDS" in detail or "NO_VALID_AUDIO" in detail or "NO_WORDS" in detail:
            raise HTTPException(422, "未识别到有效语音，请靠近麦克风、说大声一点再试")
        raise HTTPException(502, f"百炼 ASR 调用失败：{detail}")
    except Exception as e:
        raise HTTPException(500, f"语音识别异常：{e}")
    if not result["text"]:
        raise HTTPException(422, "未识别到有效语音，请重试或检查音频")
    return result

@admin_router.post("/kb/libraries")
async def kb_create_library(name: str = Form(...), description: str = Form("")) -> dict:
    """新建知识库（负责人操作，登录权限阶段再加校验）。"""
    try:
        return kb.create_library(name, description)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/kb/libraries")
async def kb_libraries() -> list[dict]:
    """知识库列表（含文档数与模板信息）。"""
    return kb.list_libraries()


@router.get("/kb/libraries/{lib_id}/template")
async def kb_get_template(lib_id: str) -> dict:
    template = kb.get_template(lib_id)
    if template is None:
        raise HTTPException(404, "该知识库暂无模板")
    return template


@router.get("/kb/libraries/{lib_id}/template/download")
async def kb_download_template(lib_id: str) -> Response:
    template = kb.get_template(lib_id)
    if template is None:
        raise HTTPException(404, "该知识库暂无模板")
    disposition = f"attachment; filename*=UTF-8''{quote(template['filename'])}"
    return Response(
        content=template["content"].encode("utf-8"),
        media_type=template["content_type"],
        headers={"Content-Disposition": disposition},
    )


@admin_router.put("/kb/libraries/{lib_id}/template")
async def kb_update_template(
    lib_id: str,
    payload: KbTemplateUpdate,
    admin: AuthUser = Depends(require_admin),
) -> dict:
    try:
        return kb.update_template(
            lib_id, payload.filename, payload.content,
            content_type=payload.content_type, updated_by=admin.username,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@admin_router.delete("/kb/libraries/{lib_id}")
async def kb_delete_library(lib_id: str) -> dict:
    """删除知识库及其下所有文档与向量。"""
    ok = kb.delete_library(lib_id)
    return {"ok": ok}


@router.get("/events")
async def list_events(session_id: str = "", limit: int = 100) -> list[dict]:
    """事件账本（L1）：原始流水，只追加不可改，支持审计回放（可按会话过滤）。"""
    return ledger.list_events(session_id or None, limit)


@router.get("/memory")
async def list_memory() -> list[dict]:
    """长期记忆列表（按最近使用排序）。"""
    return memory.list_memories()


@router.post("/memory")
async def add_memory(kind: str = Form("习惯"), content: str = Form(...)) -> dict:
    """手动添加一条记忆（长期偏好）。"""
    try:
        return memory.add_memory(kind, content)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/memory/{memory_id}")
async def delete_memory(memory_id: int) -> dict:
    """删除记忆（遗忘）。"""
    return {"ok": memory.delete_memory(memory_id)}


@admin_router.post("/kb/upload")
async def kb_upload(
    file: UploadFile = File(...),
    library_id: str = Form(""),
) -> dict:
    """上传资料到指定知识库：提取文本 → 切分 → 向量化 → 入库。"""
    data = await file.read()
    lib_id = library_id or kb.get_library_id("商品库") or ""
    if not lib_id:
        raise HTTPException(400, "请先创建知识库")
    try:
        return await kb.add_document(file.filename or "unnamed.txt", data, lib_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"知识库入库失败：{e}")


@router.get("/kb/documents")
async def kb_documents(library_id: str = "") -> list[dict]:
    """知识库文档列表（含分片数/所属库，按时间倒序；可按库过滤）。"""
    return kb.list_documents(library_id or None)


@router.post("/kb/search")
async def kb_search(
    query: str = Form(...),
    top_k: int = Form(5),
    threshold: float = Form(None),
    library: str = Form(""),
) -> dict:
    """检索测试：返回 top_k 片段与相关度；matched=最高分是否达到阈值。"""
    if not query.strip():
        raise HTTPException(400, "检索词不能为空")
    return await kb.search(query.strip(), top_k, threshold if threshold is not None else settings.kb_threshold, library or None)


@admin_router.delete("/kb/{doc_id}")
async def kb_delete(doc_id: str) -> dict:
    """删除知识库文档及其向量。"""
    return {"ok": kb.delete_document(doc_id)}


@router.get("/images", response_model=list[dict])
async def list_images() -> list[dict]:
    """列出 outputs 目录中的图片（按时间倒序），附带文件名与修改时间（画廊按日期分组用）。"""
    if not OUTPUT_DIR.exists():
        return []
    files = sorted(OUTPUT_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    result = []
    for f in files:
        if f.is_file():
            result.append({
                "url": f"/api/images/{f.name}",
                "name": f.name,
                "mtime": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
            })
    return result


@router.get("/images/{filename}")
async def get_image(filename: str) -> FileResponse:
    return FileResponse(OUTPUT_DIR / filename)

