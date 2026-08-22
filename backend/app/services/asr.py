"""语音转文字（ASR）：阿里云百炼 Qwen-Audio-3.0-ASR-Flash。

- 与 qwen3-vl 同走 multimodal-generation 接口（见 llm.py / image_gen.py）
- 音频以 Base64 Data URI 直传，无需公网 URL，本地开发零依赖
- 返回 {text, duration}：text 为转写文本，duration 为音频秒数（计费用）
"""
import base64

import httpx

from ..config import settings

_BASE = "https://dashscope.aliyuncs.com"
MM_URL = "/api/v1/services/aigc/multimodal-generation/generation"

# 官方限制：Base64 编码后 ≤10MB（原文 ≤ ~7.5MB 更保险）
MAX_AUDIO_BYTES = 7 * 1024 * 1024


async def transcribe(
    audio: bytes,
    fmt: str = "wav",
    sample_rate: int = 16000,
    timeout: float = 120.0,
) -> dict:
    """把一段音频转成文字。

    - fmt: wav / mp3 / opus（前端默认产出 16kHz 单声道 wav）
    - 返回 {"text": str, "duration": int}；网络/服务错误抛 httpx.HTTPStatusError
    """
    if not audio:
        raise ValueError("音频为空")
    if len(audio) > MAX_AUDIO_BYTES:
        raise ValueError(f"音频过大（{len(audio)} 字节 > {MAX_AUDIO_BYTES}），请控制在 1 分钟以内")

    mime = {"wav": "audio/wav", "mp3": "audio/mpeg", "opus": "audio/opus"}.get(fmt, "audio/wav")
    b64 = base64.b64encode(audio).decode()
    data_uri = f"data:{mime};base64,{b64}"

    payload = {
        "model": settings.asr_model,
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_audio", "input_audio": {"data": data_uri}},
                    ],
                }
            ]
        },
        "parameters": {"format": fmt, "sample_rate": str(sample_rate)},
    }
    headers = {
        "Authorization": f"Bearer {settings.image_api_key}",
        "Content-Type": "application/json",
        "X-DashScope-SSE": "disable",
    }

    url = (settings.image_base_url or _BASE) + MM_URL
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    text = ((data.get("output") or {}).get("text") or "").strip()
    duration = int(((data.get("usage") or {}).get("duration") or 0))
    return {"text": text, "duration": duration}
