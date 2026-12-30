"""审图：用视觉模型检查生成结果（半自动：不合格标注，用户手动重试）。

商品一致性优先：
- 有原图时，以原图为唯一真值，严格检查商品轮廓、部件、颜色、材质、Logo/文字等
- 审图优先使用 VISION_REVIEW_MODEL，不可用时自动回退 VISION_MODEL
- 解析异常或无法确认时默认不通过（fail closed），避免坏图被放行
"""
import base64
import json
import logging
from typing import List, Optional

from ..config import settings
from .llm import mm_text

logger = logging.getLogger(__name__)


def _data_url(data: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(data).decode()}"


def _parse_verdict(text: str) -> dict:
    """从视觉模型回复中解析 JSON 判定；无法确认时按不通过处理。"""
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("no json")
        obj = json.loads(text[start:end + 1])
        raw = obj.get("pass")
        if isinstance(raw, bool):
            passed = raw
        elif isinstance(raw, str):
            normalized = raw.strip().lower()
            if normalized in {"true", "pass", "yes", "通过", "合格"}:
                passed = True
            elif normalized in {"false", "fail", "no", "不通过", "不合格"}:
                passed = False
            else:
                raise ValueError("invalid pass value")
        else:
            raise ValueError("missing pass value")
        reason = str(obj.get("reason", "")).strip() or "未说明原因"
        return {"pass": passed, "reason": reason[:120]}
    except Exception:
        return {
            "pass": False,
            "reason": "审图结果无法解析，请人工确认",
            "_parse_error": True,
        }


def _review_prompt(original: Optional[bytes], requirement: str) -> str:
    if original is not None:
        return (
            "你是严格的电商商品一致性质检员。第一张图片是商品原图（唯一真值），第二张是AI编辑结果。"
            "背景/环境发生变化是预期行为，不要因为背景变化判失败；你的首要任务是检查商品主体是否保持一致。"
            "请逐项检查：1) 商品轮廓、形状、比例和透视是否一致；"
            "2) 部件数量、连接结构和朝向是否一致；"
            "3) 颜色、材质、纹理和光泽是否一致；"
            "4) Logo、品牌文字、图案、刻度等细节是否一致；"
            "5) 是否新增、缺失、替换或明显扭曲任何商品部件。"
            "商品主体只要有一项可见不一致或无法确认，就必须 pass=false。"
            f"同时检查背景/场景和风格是否符合需求：{requirement}。"
            '只输出JSON，不要解释：{"pass": true或false, "reason": "一句话原因（40字内）"}'
        )
    return (
        "你是电商图片质检员。请检查这张AI生成图是否存在明显结构错误、部件畸变、多余或缺失部件、"
        "文字/Logo乱码、透视不自然等问题，并检查画面是否符合需求："
        f"{requirement}。"
        '有明显问题就 pass=false；整体自然且符合需求才 pass=true。'
        '只输出JSON，不要解释：{"pass": true或false, "reason": "一句话原因（40字内）"}'
    )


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
    content.append({"text": _review_prompt(original, requirement)})

    # 审图优先使用更强模型；如果账号未开通或调用失败，再回退到识别模型。
    models: List[str] = []
    for model in (settings.vision_review_model, settings.vision_model):
        if model and model not in models:
            models.append(model)
    if not models:
        raise RuntimeError("未配置 VISION_REVIEW_MODEL / VISION_MODEL")

    last_error: Optional[Exception] = None
    for index, model in enumerate(models):
        try:
            text = await mm_text(
                {
                    "model": model,
                    "input": {"messages": [{"role": "user", "content": content}]},
                }
            )
            verdict = _parse_verdict(text)
            parse_error = bool(verdict.pop("_parse_error", False))
            if parse_error:
                last_error = ValueError(f"{model} 返回的审图结果无法解析")
                if index < len(models) - 1:
                    logger.warning("审图模型 %s 返回格式异常，尝试回退到 %s", model, models[index + 1])
                    continue
            return verdict
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if index < len(models) - 1:
                logger.warning("审图模型 %s 调用失败，尝试回退到 %s：%s", model, models[index + 1], exc)
                continue
            raise
    if last_error:
        raise last_error
    return {"pass": False, "reason": "审图失败，请人工确认"}
