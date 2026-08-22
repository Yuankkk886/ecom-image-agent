"""审图：用视觉模型检查生成结果（半自动：不合格标注，用户手动重试）。"""
import base64
import json
from typing import List, Optional

from ..config import settings
from .llm import mm_text


def _data_url(data: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(data).decode()}"


def _parse_verdict(text: str) -> dict:
    """从视觉模型回复中提取 JSON 判定；解析失败默认放行。"""
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("no json")
        obj = json.loads(text[start:end + 1])
        return {"pass": bool(obj.get("pass")), "reason": str(obj.get("reason", ""))}
    except Exception:
        return {"pass": True, "reason": ""}


async def review_image(
    original: Optional[bytes],
    result: bytes,
    requirement: str,
) -> dict:
    """
    质检生成图：
    - original: 商品原图（换背景时用于比对保真；文生图传 None）
    - result: 生成结果图
    - requirement: 用户需求/场景描述
    返回 {"pass": bool, "reason": str}
    """
    content: List[dict] = []
    if original is not None:
        content.append({"image": _data_url(original)})
    content.append({"image": _data_url(result)})
    prompt = (
        "这是商品原图" + ("（第一张）" if original is not None else "")
        + f"和AI生成的图片。请检查两点：1) 生成图中的商品是否真实自然、有无变形走样、是否多出或缺失部件；"
        + f"2) 场景/风格是否符合要求：{requirement}。"
        + '只输出JSON：{"pass": true或false, "reason": "一句话原因（30字内）"}'
    )
    content.append({"text": prompt})
    text = await mm_text(
        {
            "model": settings.vision_model,
            "input": {"messages": [{"role": "user", "content": content}]},
        }
    )
    return _parse_verdict(text)
