"""生图服务：阿里云百炼（DashScope）。

- Qwen-Image 系列（qwen-image*）：multimodal-generation 同步接口
- 图像编辑（换背景/编辑）：同一接口，带参考图片输入，模型由 IMAGE_EDIT_MODEL 配置
- 通义万相 wan 系列（wan*/wanx*）：text2image 异步接口
"""
import asyncio
import base64
from typing import List, Optional

import httpx

from ..config import settings

_BASE = "https://dashscope.aliyuncs.com"
T2I_URL = "/api/v1/services/aigc/text2image/image-synthesis"
MM_URL = "/api/v1/services/aigc/multimodal-generation/generation"
TASK_URL = "/api/v1/tasks/"


def _auth() -> str:
    return f"Bearer {settings.image_api_key}"


def _is_qwen_image() -> bool:
    return settings.image_model.lower().startswith("qwen-image")


async def _mm_generate(payload: dict) -> List[str]:
    """同步多模态生成（Qwen-Image / Qwen-Image-Edit 共用），返回图片 URL 列表。"""
    url = (settings.image_base_url or _BASE) + MM_URL
    headers = {"Authorization": _auth(), "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=300) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    urls: List[str] = []
    for choice in data.get("output", {}).get("choices", []):
        for item in choice.get("message", {}).get("content", []):
            if item.get("image"):
                urls.append(item["image"])
    return urls


async def _wanx_generate(prompt: str, count: int) -> List[str]:
    """通义万相（wan*/wanx*）：异步 text2image。"""
    url = (settings.image_base_url or _BASE) + T2I_URL
    payload = {
        "model": settings.image_model,
        "input": {"prompt": prompt},
        "parameters": {"size": "1024*1024", "n": min(count, 4)},
    }
    headers = {"Authorization": _auth(), "Content-Type": "application/json", "X-DashScope-Async": "enable"}

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        task_id = resp.json()["output"]["task_id"]

    task_url = (settings.image_base_url or _BASE) + TASK_URL + task_id
    async with httpx.AsyncClient(timeout=30) as client:
        for _ in range(120):
            resp = await client.get(task_url, headers={"Authorization": _auth()})
            resp.raise_for_status()
            data = resp.json()
            status = data["output"]["task_status"]
            if status == "SUCCEEDED":
                return [item["url"] for item in data["output"].get("results", [])]
            if status in ("FAILED", "CANCELED", "UNKNOWN"):
                msg = data.get("output", {}).get("message", "")
                raise RuntimeError(f"生图任务失败: {status} {msg}")
            await asyncio.sleep(5)
    raise TimeoutError("生图任务超时")


async def generate_image(
    prompt: str,
    ref_image_path: Optional[str] = None,
    count: int = 1,
) -> List[bytes]:
    """文生图：生成图片并返回字节列表。"""
    if not settings.image_api_key:
        raise RuntimeError("未配置 IMAGE_API_KEY，请先在 backend/.env 中填入")

    if _is_qwen_image():
        payload = {
            "model": settings.image_model,
            "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]},
            "parameters": {"size": "1024*1024", "n": min(count, 4)},
        }
        urls = await _mm_generate(payload)
    else:
        urls = await _wanx_generate(prompt, count)

    async with httpx.AsyncClient(timeout=120) as client:
        return [(await client.get(url)).content for url in urls]


async def edit_image(image_bytes: bytes, instruction: str, count: int = 1) -> List[bytes]:
    """
    图像编辑：保留原图主体，按指令修改（换背景 / 换场景 / 调风格）。
    使用 IMAGE_EDIT_MODEL（当前默认 qwen-image-2.0）。
    """
    if not settings.image_api_key:
        raise RuntimeError("未配置 IMAGE_API_KEY，请先在 backend/.env 中填入")
    if not settings.image_edit_model:
        raise RuntimeError("未配置 IMAGE_EDIT_MODEL，请在 backend/.env 中设置")

    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": settings.image_edit_model,
        "input": {"messages": [{"role": "user", "content": [
            {"image": f"data:image/png;base64,{b64}"},
            {"text": instruction},
        ]}]},
        "parameters": {"size": "1024*1024", "n": min(count, 4)},
    }
    urls = await _mm_generate(payload)

    async with httpx.AsyncClient(timeout=120) as client:
        return [(await client.get(url)).content for url in urls]
