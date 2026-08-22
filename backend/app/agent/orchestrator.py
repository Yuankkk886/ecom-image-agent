"""Agent 编排层：把一次生图任务拆解为 识别商品 → 生成提示词 → 抠图 → 生图 → 保存结果。"""
import asyncio
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

from ..config import settings
from ..store import TASK_TTL
from ..services import image_gen, llm
from ..services.inpaint import change_background
from ..storage import save_output

logger = logging.getLogger(__name__)


class TaskStore:
    """任务状态存储：Redis 优先，内存兜底（Redis 支持多实例共享、TTL）。"""

    def __init__(self) -> None:
        self._tasks: Dict[str, dict] = {}
        self._recent: List[str] = []
        self._lock = asyncio.Lock()
        self._redis = None

    def _r(self):
        if settings.storage_backend != "redis":
            return None
        try:
            if self._redis is None:
                import redis as redis_lib
                self._redis = redis_lib.Redis.from_url(settings.redis_url, decode_responses=True, protocol=2)
            if self._redis.ping():
                return self._redis
        except Exception:
            pass
        return None

    async def create(self, task_id: str, data: dict) -> None:
        async with self._lock:
            task = {"task_id": task_id, "status": "pending", "images": [], "message": None, **data}
            r = self._r()
            if r is not None:
                r.set(f"task:{task_id}", json.dumps(task, ensure_ascii=False), ex=TASK_TTL)
                r.lpush("tasks:recent", task_id)
                r.ltrim("tasks:recent", 0, 19)
            else:
                self._tasks[task_id] = task
                self._recent.insert(0, task_id)
                self._recent = self._recent[:20]

    async def update(self, task_id: str, **fields) -> None:
        async with self._lock:
            r = self._r()
            if r is not None:
                data = r.get(f"task:{task_id}")
                if data is not None:
                    task = json.loads(data)
                    task.update(fields)
                    r.set(f"task:{task_id}", json.dumps(task, ensure_ascii=False), ex=TASK_TTL)
            elif task_id in self._tasks:
                self._tasks[task_id].update(fields)

    async def get(self, task_id: str) -> Optional[dict]:
        r = self._r()
        if r is not None:
            data = r.get(f"task:{task_id}")
            return json.loads(data) if data else None
        return self._tasks.get(task_id)

    async def recent(self, limit: int = 10) -> List[dict]:
        r = self._r()
        if r is not None:
            ids = r.lrange("tasks:recent", 0, limit - 1)
            out = []
            for tid in ids:
                data = r.get(f"task:{tid}")
                if data:
                    out.append(json.loads(data))
            return out
        return [self._tasks[i] for i in self._recent[:limit] if i in self._tasks]


task_store = TaskStore()


async def run_generation(
    task_id: str,
    product_path: Path,
    product_desc: str,
    requirement: str,
    style: str,
    count: int,
) -> None:
    """
    生图主流程（每个任务一个协程）：
    识别商品 → 生成提示词 → （抠图）→ 生图 → 保存结果 → 更新任务状态。
    """
    try:
        await task_store.update(task_id, status="running")

        # 1) 商品描述：用户没填就自动识别；识别失败再退回用户需求文本
        if product_desc:
            desc = product_desc
        else:
            try:
                desc = await llm.describe_product(product_path.read_bytes())
                logger.info("[%s] 自动识别商品: %s", task_id, desc)
            except Exception:
                desc = requirement

        # 2) 提示词生成（LLM）
        prompt = llm.generate_image_prompt(desc, style, requirement)
        logger.info("[%s] prompt=%s", task_id, prompt)

        # 3) 抠图（可选，为后续局部重绘做准备）
        # TODO: 调 bg_removal.remove_background，得到透明底商品图

        # 4) 生图（骨架版：文生图；后续加"参考图"实现商品一致性）
        images = await image_gen.generate_image(prompt, ref_image_path=str(product_path), count=count)

        # 5) 保存结果并更新状态
        urls = []
        for data in images:
            path = save_output(data)
            urls.append(f"/api/images/{path.name}")
        await task_store.update(task_id, status="done", images=urls)
    except Exception as exc:  # noqa: BLE001
        logger.exception("[%s] 生成失败", task_id)
        await task_store.update(task_id, status="failed", message=str(exc))


async def run_change_background(
    task_id: str,
    product_path: Path,
    scene: str,
    style: str,
    count: int,
) -> None:
    """换背景任务：保留商品原样，替换背景/场景。"""
    try:
        await task_store.update(task_id, status="running")
        logger.info("[%s] change_background scene=%s style=%s", task_id, scene, style)

        images = await change_background(product_path, scene, style, count=count)

        urls = []
        for data in images:
            path = save_output(data)
            urls.append(f"/api/images/{path.name}")
        await task_store.update(task_id, status="done", images=urls)
    except Exception as exc:  # noqa: BLE001
        logger.exception("[%s] 换背景失败", task_id)
        await task_store.update(task_id, status="failed", message=str(exc))
