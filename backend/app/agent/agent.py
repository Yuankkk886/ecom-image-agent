"""L2 Agent：多轮对话 + 意图理解 + 工具调用（OpenAI 兼容 function calling）。

用户可以和 Agent 对话，Agent 根据意图自动选择：
- generate_image：文生图
- change_background：保留商品换背景
- describe_product：识别商品
"""
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

from .. import store
from ..services import image_gen, kb, ledger, llm, memory
from ..config import settings
from ..services.inpaint import change_background
from ..services.review import review_image
from ..storage import save_output, save_product

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是"电商生图 Agent"，帮助电商卖家生成商品营销图。你可以使用以下工具：
1. generate_image：文生图，仅在没有商品原图时生成纯创意图（不依赖商品原图）
2. change_background：保留商品原样，把背景/场景替换成指定场景（有商品原图时必须使用）
3. describe_product：识别当前会话中的商品并输出描述
4. search_knowledge_base：查询商品知识库（商品卖点/规格/品牌规范/活动信息），返回相关知识点与相关度分数

规则：
- 商品一致性最高优先级：只要当前会话已有商品原图，所有改图、换背景、换场景、节日海报、营销图需求都必须调用 change_background，严禁调用 generate_image。
- generate_image 仅用于当前会话没有商品原图、且用户明确需要全新创意图/概念图的场景。
- 还没上传商品图但用户要求换背景/识别商品时，先请用户上传商品图。
- change_background 只负责背景/环境；不要把商品描述当成重新绘制指令，场景描述应聚焦背景、光线、构图和氛围。
- 涉及具体商品卖点、品牌规范（主色/字体/禁用词）、活动信息且你不确定时，先调用 search_knowledge_base 获取准确信息，再生成或回答。
- search_knowledge_base 返回 matched=false 时（无论指定库还是全部库），不要编造知识库内容，按统一流程处理：
  · 用户已提供商品图/描述 → 按用户提供的信息生成，并在回复里说明是哪个库未命中（如"商品库未命中，知识库暂无该商品资料，可让负责人上传更新"）；
  · 用户既没传商品图也没给描述 → 主动请用户提供「商品样例图 + 语言描述」后再生成。
- 中文回复，简洁；生成完成后用一两句话说明结果。
"""

TOOLS: List[dict] = [
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": "文生图：仅在当前会话没有商品原图时生成全新创意图；有商品原图时禁止调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_desc": {"type": "string", "description": "商品描述"},
                    "requirement": {"type": "string", "description": "用户想要的效果/场景"},
                    "style": {"type": "string", "description": "风格关键词"},
                },
                "required": ["requirement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "change_background",
            "description": "商品保真编辑：保留商品原样，仅替换背景/场景。当前会话有商品原图时，所有图像生成需求都必须调用本工具。",
            "parameters": {
                "type": "object",
                "properties": {
                    "scene": {"type": "string", "description": "目标场景，如：咖啡馆木桌、暖色调"},
                    "style": {"type": "string", "description": "附加风格，可为空"},
                },
                "required": ["scene"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_product",
            "description": "识别当前会话中的商品并输出描述（需要商品原图）。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": (
                "查询商品知识库（商品卖点/规格/材质/适用人群/品牌规范/活动信息）。"
                "当用户提到具体商品、品牌、规格、活动，或需要按品牌规范（主色/字体/禁用词）生成时调用。"
                "query 尽量用商品名称或「品牌+型号」，如：竹影 Pro1 智能手机，不要加'的卖点/规格'等后缀。"
                "返回相关知识点与相关度分数；相关度低于阈值时 matched=false。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索词，如：某手机的主打卖点 / 品牌主色 / 秋季活动"},
                    "library": {
                        "type": "string",
                        "enum": ["商品库", "品牌视觉规范库", "活动库", "全部"],
                        "description": "按问题类型选择：商品卖点/规格/材质→商品库；品牌主色/字体/禁用词→品牌视觉规范库；活动主题/利益点→活动库；跨库或不确定→全部（默认）",
                    },
                },
                "required": ["query"],
            },
        },
    },
]


class ChatSession:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.product_path: Optional[Path] = None
        self.messages: List[dict] = []
        self.images: List[str] = []
        self.last_tool: Optional[dict] = None
        self.summary: str = ""  # L2 长对话摘要（内存缓存，可重建）


class SessionStore:
    """会话存储：内存缓存 + SQLite 落盘（重启后按 session_id 恢复）。"""

    def __init__(self) -> None:
        self._cache: Dict[str, ChatSession] = {}

    def get(self, session_id: str) -> ChatSession:
        if session_id in self._cache:
            return self._cache[session_id]

        row = store.load_session(session_id)
        if row is not None:
            session = ChatSession(session_id)
            session.product_path = Path(row["product_path"]) if row["product_path"] else None
            session.messages = row["messages"]
            session.images = row["images"]
            self._cache[session_id] = session
            return session

        session = ChatSession(session_id)
        self._cache[session_id] = session
        return session

    def save(self, session_id: str) -> None:
        session = self._cache.get(session_id)
        if session is None:
            return
        store.save_session(
            session_id,
            str(session.product_path) if session.product_path else None,
            session.messages,
            session.images,
        )

    def remove(self, session_id: str) -> None:
        """从内存缓存移除（配合数据库删除）。"""
        self._cache.pop(session_id, None)


session_store = SessionStore()


def _available_tools(session: ChatSession) -> List[dict]:
    """商品一致性路由：有商品原图时彻底移除文生图工具，强制走图像编辑。"""
    if session.product_path is not None:
        return [tool for tool in TOOLS if tool["function"]["name"] != "generate_image"]
    return TOOLS


def _save(data: bytes) -> str:
    path = save_output(data)
    return f"/api/images/{path.name}"


async def _run_tool(name: str, args: dict, session: ChatSession) -> dict:
    """执行工具，返回给 LLM 的 JSON 结果。"""
    try:
        if name == "generate_image":
            if session.product_path is not None:
                return {
                    "ok": False,
                    "error": (
                        "当前会话已有商品原图。为保证商品一致性，禁止调用 generate_image；"
                        "请改用 change_background，仅描述目标背景/场景和风格。"
                    ),
                }
            desc = args.get("product_desc", "")
            req = args.get("requirement", "")
            style = args.get("style", "电商白底图")
            prompt = llm.generate_image_prompt(desc, style, req)
            imgs = await image_gen.generate_image(prompt, count=1)
            urls = [_save(img) for img in imgs]
            session.images.extend(urls)
            session.last_tool = {"name": name, "args": args, "model_id": llm.current_model_id()}
            reviews = []
            for data in imgs:
                reviews.append(await review_image(None, data, f"{req} {style}"))
            ledger.append_event(session.session_id, "images_generated", {
                "tool": name, "prompt": prompt[:120], "images": urls,
                "reviews": [{"pass": r.get("pass"), "reason": r.get("reason", "")} for r in reviews],
            })
            return {"ok": True, "images": urls, "reviews": reviews}

        if name == "change_background":
            if session.product_path is None:
                return {"ok": False, "error": "还没有商品图，请先让用户上传商品图"}
            scene = args.get("scene", "")
            style = args.get("style", "")
            imgs = await change_background(session.product_path, scene, style, count=1)
            urls = [_save(img) for img in imgs]
            session.images.extend(urls)
            session.last_tool = {"name": name, "args": args, "model_id": llm.current_model_id()}
            original = session.product_path.read_bytes() if session.product_path else None
            reviews = []
            for data in imgs:
                reviews.append(await review_image(original, data, f"{scene} {style}"))
            ledger.append_event(session.session_id, "images_generated", {
                "tool": name, "scene": scene, "style": style, "images": urls,
                "reviews": [{"pass": r.get("pass"), "reason": r.get("reason", "")} for r in reviews],
            })
            return {"ok": True, "images": urls, "reviews": reviews}

        if name == "describe_product":
            if session.product_path is None:
                return {"ok": False, "error": "还没有商品图，请先让用户上传商品图"}
            desc = await llm.describe_product(session.product_path.read_bytes())
            return {"ok": True, "description": desc}

        if name == "search_knowledge_base":
            query = args.get("query", "").strip()
            if not query:
                return {"ok": False, "error": "检索词不能为空"}
            library = args.get("library", "全部") or "全部"
            result = await kb.search(query, library=library if library != "全部" else None)
            injectable_hits = result.get("injectable_hits", [])
            # 只把达到阈值的片段交给 LLM，低于阈值的结果仅用于页面检索测试展示。
            return {
                "ok": True,
                "matched": result["matched"],
                "threshold": result["threshold"],
                "library": result["library"],
                "hits": injectable_hits,
                "below_threshold_count": len(result.get("hits", [])) - len(injectable_hits),
                "message": result.get("message", ""),
            }

        return {"ok": False, "error": f"未知工具 {name}"}
    except Exception as exc:  # noqa: BLE001
        logger.exception("tool %s failed", name)
        return {"ok": False, "error": str(exc)}


async def _build_context(session, query: str = ""):
    """构造 LLM 上下文：系统提示 + 用户长期记忆（按当前消息向量检索）+ 历史摘要 + 会话消息。"""
    system = SYSTEM_PROMPT
    mem_block = await memory.get_memory_block(query=query)
    if mem_block:
        system += "\n\n" + mem_block
    ctx = [{"role": "system", "content": system}]
    msgs = session.messages
    if session.summary and len(msgs) > settings.memory_summary_threshold:
        ctx.append({"role": "system", "content": f"【历史摘要】{session.summary}"})
        ctx.extend(msgs[-settings.memory_summary_keep:])
    else:
        ctx.extend(msgs)
    return ctx


def _recent_conversation(messages, limit: int = 6) -> str:
    """取最近几轮用户/助手文本，用于记忆抽取。"""
    parts = []
    for m in messages[-limit:]:
        role = "用户" if m.get("role") == "user" else ("助手" if m.get("role") == "assistant" else None)
        content = m.get("content", "")
        if role and isinstance(content, str) and content.strip():
            parts.append(f"{role}: {content[:200]}")
    return "\n".join(parts)


async def run_chat(
    session_id: str,
    message: str,
    product_bytes: Optional[bytes],
) -> dict:
    """处理一轮对话：LLM 决策 -> 执行工具 -> 返回最终回复与图片。"""
    session = session_store.get(session_id)
    if product_bytes is not None:
        session.product_path = save_product(product_bytes)
        message = f"[用户已上传一张商品图] {message}"

    session.messages.append({"role": "user", "content": message})
    ledger.append_event(session_id, "user_message", {"message": message, "product_uploaded": bool(product_bytes)})

    reply = ""
    turn_reviews = []
    turn_start = len(session.images)
    for _ in range(5):  # 最多 5 轮工具调用
        resp = llm.chat_completion(
            await _build_context(session, query=message),
            tools=_available_tools(session),
        )
        msg = resp.choices[0].message
        if not getattr(msg, "tool_calls", None):
            reply = msg.content or ""
            break

        session.messages.append(msg.model_dump(exclude_none=True))
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = await _run_tool(tc.function.name, args, session)
            turn_reviews.extend(result.get("reviews", []))
            content = json.dumps(result, ensure_ascii=False)
            session.messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})

    # 质检未通过的图片，在回复里追加提示
    failed = [r for r in turn_reviews if not r.get("pass")]
    if failed:
        reasons = "；".join((r.get("reason") or "未知原因") for r in failed)
        reply = (reply + f"\n\n⚠️ 有图片未通过自动质检（{reasons}），可点「重新生成」重试。").strip()

    # 记录本条回复及其本轮生成的图片（按生成顺序，最后一张为最新）
    turn_images = session.images[turn_start:]
    session.messages.append({"role": "assistant", "content": reply, "images": turn_images, "reviews": turn_reviews})

    # 记忆：对话后抽取用户长期偏好 + 去重合并（失败静默，不影响主流程）
    memorized: List[dict] = []
    if turn_images or len(message.strip()) >= 10:
        try:
            conv = _recent_conversation(session.messages)
            items = await memory.extract_preferences(conv)
            if items:
                memorized = await memory.merge_new_preferences(items, source_session=session_id)
        except Exception:
            pass

    # L2 长对话压缩：超阈值则生成/更新摘要（早期消息 → 摘要，原文保留作账本）
    if len(session.messages) >= settings.memory_summary_threshold:
        try:
            old_msgs = session.messages[: len(session.messages) - settings.memory_summary_keep]
            session.summary = await memory.summarize_conversation(old_msgs, session.summary)
        except Exception:
            pass

    session_store.save(session_id)
    return {
        "session_id": session_id,
        "reply": reply,
        "images": turn_images,
        "reviews": turn_reviews,
        "memorized": memorized,
    }


async def regenerate(session_id: str) -> dict:
    """手动重试：重放最后一次生图/换背景工具调用，并重新质检。"""
    session = session_store.get(session_id)
    if session.last_tool is None:
        return {"session_id": session_id, "reply": "没有可重新生成的内容", "images": [], "reviews": []}

    name, args = session.last_tool["name"], session.last_tool["args"]
    model_id = session.last_tool.get("model_id")
    if model_id:
        with llm.use_model(model_id):
            result = await _run_tool(name, args, session)
    else:
        result = await _run_tool(name, args, session)
    urls = result.get("images", [])
    reviews = result.get("reviews", [])
    failed = [r for r in reviews if not r.get("pass")]
    if failed:
        reasons = "；".join((r.get("reason") or "未知原因") for r in failed)
        reply = f"已重新生成，但质检仍未通过（{reasons}）。可再点一次，或修改需求后重试。"
    else:
        reply = "已重新生成，质检通过 ✅"

    session.messages.append({"role": "assistant", "content": reply, "images": urls, "reviews": reviews})
    ledger.append_event(session_id, "regenerate", {"tool": name, "args": args, "images": urls,
                                                    "reviews": [{"pass": r.get("pass"), "reason": r.get("reason", "")} for r in reviews]})
    session_store.save(session_id)
    return {"session_id": session_id, "reply": reply, "images": urls, "reviews": reviews}
