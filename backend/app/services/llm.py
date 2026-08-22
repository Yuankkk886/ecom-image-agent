"""LLM 封装：
- DeepSeek：生成生图提示词（文本）
- 阿里云百炼 qwen3-vl：视觉识别商品描述
"""
import base64
from typing import List

import httpx
from openai import OpenAI

from ..config import settings

_client: OpenAI | None = None

_BASE = "https://dashscope.aliyuncs.com"
MM_URL = "/api/v1/services/aigc/multimodal-generation/generation"


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url)
    return _client


def chat_completion(messages, tools=None, temperature: float = 0.7):
    """调用 DeepSeek，支持 function calling（tools）。"""
    return get_client().chat.completions.create(
        model=settings.llm_model,
        messages=messages,
        tools=tools,
        temperature=temperature,
    )


def generate_image_prompt(product_desc: str, style: str, requirement: str) -> str:
    """根据商品描述 + 风格 + 用户需求，生成一段高质量生图提示词（英文）。"""
    messages = [
        {
            "role": "system",
            "content": (
                "你是一名电商视觉设计师，负责把商品描述转成高质量的生图提示词（用英文输出）。"
                "提示词要包含：主体商品、场景/背景、光影、构图、镜头、风格关键词。"
                "只输出提示词本身，不要解释。"
            ),
        },
        {
            "role": "user",
            "content": f"商品：{product_desc}\n风格/场景：{style}\n附加需求：{requirement}",
        },
    ]
    resp = get_client().chat.completions.create(
        model=settings.llm_model,
        messages=messages,
        temperature=0.7,
    )
    return resp.choices[0].message.content.strip()


async def mm_text(payload: dict) -> str:
    """调用百炼多模态接口，提取返回的文本内容。"""
    url = (settings.image_base_url or _BASE) + MM_URL
    headers = {"Authorization": f"Bearer {settings.image_api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    parts: List[str] = []
    for choice in data.get("output", {}).get("choices", []):
        for item in choice.get("message", {}).get("content", []):
            if item.get("text"):
                parts.append(item["text"])
    return "\n".join(parts).strip()


async def describe_product(image_bytes: bytes) -> str:
    """用 qwen3-vl-flash 识别商品，返回一句话中文描述。"""
    if not settings.image_api_key:
        raise RuntimeError("未配置 IMAGE_API_KEY，无法使用视觉识别")
    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": settings.vision_model,
        "input": {"messages": [{"role": "user", "content": [
            {"image": f"data:image/png;base64,{b64}"},
            {"text": "用一句话简洁描述图片里的商品：类型、颜色、款式、拍摄角度。只输出描述，不要解释。"},
        ]}]},
    }
    return await mm_text(payload)
