"""LLM 服务：多供应商 OpenAI 兼容适配 + 百炼视觉识别。

对话、工具调用、图片提示词、记忆抽取/摘要统一走当前选择的模型。
"""
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterator, List, Optional

import httpx
from openai import APIConnectionError, APIStatusError, AuthenticationError, OpenAI, OpenAIError, RateLimitError

from ..config import settings
from . import model_registry
from .model_registry import ModelConfigError, ModelSpec

_BASE = "https://dashscope.aliyuncs.com"
MM_URL = "/api/v1/services/aigc/multimodal-generation/generation"

_clients: Dict[str, OpenAI] = {}
_active_model_id: ContextVar[Optional[str]] = ContextVar("active_llm_model_id", default=None)


class LLMServiceError(RuntimeError):
    """上游模型服务调用失败。"""


def _client_for(spec: ModelSpec) -> OpenAI:
    if not spec.configured:
        missing = "、".join(spec.missing_config)
        raise ModelConfigError(
            f"模型 {spec.provider_label} / {spec.model} 尚未配置，"
            f"请在 backend/.env 设置 {missing}"
        )
    client = _clients.get(spec.id)
    if client is None:
        client = OpenAI(api_key=spec.api_key, base_url=spec.base_url)
        _clients[spec.id] = client
    return client


def current_model_id() -> Optional[str]:
    return _active_model_id.get()


def resolve_model(model_id: Optional[str] = None) -> ModelSpec:
    """解析显式 model_id；未传时使用当前上下文模型或默认模型。"""
    selector = model_id if model_id is not None else _active_model_id.get()
    return model_registry.resolve_model(selector, require_configured=True)


def get_client(model_id: Optional[str] = None) -> OpenAI:
    return _client_for(resolve_model(model_id))


@contextmanager
def use_model(model_id: Optional[str] = None) -> Iterator[ModelSpec]:
    """在上下文内切换模型；期间记忆抽取、摘要和提示词生成都会复用该模型。"""
    spec = model_registry.resolve_model(model_id, require_configured=True)
    token = _active_model_id.set(spec.id)
    try:
        yield spec
    finally:
        _active_model_id.reset(token)


def _friendly_error(spec: ModelSpec, exc: OpenAIError) -> str:
    name = f"{spec.provider_label} / {spec.model}"
    if isinstance(exc, AuthenticationError):
        return f"{name} 鉴权失败，请检查 {spec.api_key_env}"
    if isinstance(exc, RateLimitError):
        return f"{name} 请求过于频繁或额度不足，请稍后重试"
    if isinstance(exc, APIConnectionError):
        return f"无法连接 {name}，请检查网络或 base URL：{spec.base_url}"
    if isinstance(exc, APIStatusError):
        detail = (getattr(exc, "message", "") or str(exc)).strip()
        return f"{name} 调用失败（HTTP {exc.status_code}）：{detail[:300]}"
    return f"{name} 调用失败：{str(exc)[:300]}"


def _completion(
    messages,
    *,
    tools=None,
    temperature: float = 0.7,
    model_id: Optional[str] = None,
):
    spec = resolve_model(model_id)
    kwargs = {
        "model": spec.model,
        "messages": messages,
        "temperature": temperature,
    }
    if tools:
        kwargs["tools"] = tools
    try:
        return _client_for(spec).chat.completions.create(**kwargs)
    except OpenAIError as exc:
        raise LLMServiceError(_friendly_error(spec, exc)) from exc


def chat_completion(messages, tools=None, temperature: float = 0.7, model_id: Optional[str] = None):
    """调用当前选择的多供应商模型，支持 OpenAI 兼容 function calling。"""
    return _completion(messages, tools=tools, temperature=temperature, model_id=model_id)


def generate_image_prompt(
    product_desc: str,
    style: str,
    requirement: str,
    model_id: Optional[str] = None,
) -> str:
    """根据商品描述 + 风格 + 用户需求，生成一段高质量英文生图提示词。"""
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
    resp = _completion(messages, temperature=0.7, model_id=model_id)
    return (resp.choices[0].message.content or "").strip()


async def mm_text(payload: dict) -> str:
    """调用百炼多模态接口，提取返回的文本内容。"""
    if not settings.image_api_key:
        raise ModelConfigError("未配置 IMAGE_API_KEY，无法使用视觉识别/审图")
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
    """用当前 VISION_MODEL 识别商品，返回一句话中文描述。"""
    b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": settings.vision_model,
        "input": {"messages": [{"role": "user", "content": [
            {"image": f"data:image/png;base64,{b64}"},
            {"text": "用一句话简洁描述图片里的商品：类型、颜色、款式、拍摄角度。只输出描述，不要解释。"},
        ]}]},
    }
    return await mm_text(payload)
