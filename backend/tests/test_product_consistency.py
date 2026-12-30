import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.agent.agent import ChatSession, _available_tools, _run_tool
from app.config import Settings, settings
from app.services import inpaint, model_registry, review


class ReviewParsingTests(unittest.TestCase):
    def test_bool_and_string_verdicts(self):
        self.assertTrue(review._parse_verdict('{"pass": true, "reason": "一致"}')["pass"])
        self.assertFalse(review._parse_verdict('{"pass": false, "reason": "变形"}')["pass"])
        self.assertFalse(review._parse_verdict('{"pass": "false", "reason": "变形"}')["pass"])
        self.assertTrue(review._parse_verdict('{"pass": "通过", "reason": "一致"}')["pass"])

    def test_unparseable_review_fails_closed(self):
        verdict = review._parse_verdict("模型拒绝返回 JSON")
        self.assertFalse(verdict["pass"])
        self.assertIn("无法解析", verdict["reason"])

    def test_default_review_model_is_stronger_and_configurable(self):
        cfg = Settings(_env_file=None)
        self.assertEqual(cfg.vision_model, "qwen3-vl-plus")
        self.assertEqual(cfg.vision_review_model, "qwen3-vl-plus")

    def test_models_payload_exposes_review_model(self):
        payload = model_registry.models_payload()
        self.assertIn("vision_review", payload["image_models"])


class ReviewFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_model_failure_falls_back_to_vision_model(self):
        old_review = settings.vision_review_model
        old_vision = settings.vision_model
        calls = []
        payloads = []

        async def fake_mm(payload):
            model = payload["model"]
            calls.append(model)
            payloads.append(payload)
            if model == "review-primary":
                raise RuntimeError("model unavailable")
            return '{"pass": false, "reason": "商品部件发生变形"}'

        try:
            settings.vision_review_model = "review-primary"
            settings.vision_model = "vision-fallback"
            with patch.object(review, "mm_text", new=fake_mm):
                verdict = await review.review_image(b"original", b"generated", "咖啡馆背景")
        finally:
            settings.vision_review_model = old_review
            settings.vision_model = old_vision

        self.assertEqual(calls, ["review-primary", "vision-fallback"])
        self.assertFalse(verdict["pass"])
        self.assertIn("变形", verdict["reason"])
        prompt = payloads[-1]["input"]["messages"][0]["content"][-1]["text"]
        self.assertIn("唯一真值", prompt)
        self.assertIn("Logo", prompt)
        self.assertIn("必须 pass=false", prompt)

    async def test_unparseable_primary_review_falls_back(self):
        old_review = settings.vision_review_model
        old_vision = settings.vision_model
        calls = []

        async def fake_mm(payload):
            model = payload["model"]
            calls.append(model)
            if model == "review-primary":
                return "not json"
            return '{"pass": true, "reason": "商品保持一致"}'

        try:
            settings.vision_review_model = "review-primary"
            settings.vision_model = "vision-fallback"
            with patch.object(review, "mm_text", new=fake_mm):
                verdict = await review.review_image(b"original", b"generated", "白底")
        finally:
            settings.vision_review_model = old_review
            settings.vision_model = old_vision

        self.assertEqual(calls, ["review-primary", "vision-fallback"])
        self.assertTrue(verdict["pass"])


class ProductConsistencyGuardTests(unittest.IsolatedAsyncioTestCase):
    def test_generate_image_tool_is_removed_when_product_image_exists(self):
        session = ChatSession("tool-list-test")
        session.product_path = Path("fake-product.png")
        with_image = {t["function"]["name"] for t in _available_tools(session)}
        self.assertNotIn("generate_image", with_image)
        self.assertIn("change_background", with_image)
        session.product_path = None
        without_image = {t["function"]["name"] for t in _available_tools(session)}
        self.assertIn("generate_image", without_image)

    async def test_generate_image_is_blocked_when_product_image_exists(self):
        session = ChatSession("consistency-test")
        session.product_path = Path("fake-product.png")
        with patch.object(review, "review_image", new=AsyncMock()) as review_mock:
            # review 不应被触发；如果路由保护失效，patch 可以避免真实网络调用。
            with patch("app.agent.agent.llm.generate_image_prompt") as prompt_mock:
                result = await _run_tool(
                    "generate_image",
                    {"product_desc": "手机", "requirement": "咖啡馆海报", "style": "暖色"},
                    session,
                )
        self.assertFalse(result["ok"])
        self.assertIn("change_background", result["error"])
        prompt_mock.assert_not_called()
        review_mock.assert_not_awaited()

    async def test_edit_instruction_locks_product_subject(self):
        captured = {}

        async def fake_edit(image_bytes, instruction, count=1):
            captured["image_bytes"] = image_bytes
            captured["instruction"] = instruction
            return [b"image-result"]

        with tempfile.TemporaryDirectory() as tmp:
            product = Path(tmp) / "product.png"
            product.write_bytes(b"fake-image")
            with patch.object(inpaint, "edit_image", new=fake_edit):
                result = await inpaint.change_background(product, "咖啡馆木桌", "暖色调")

        self.assertEqual(result, [b"image-result"])
        instruction = captured["instruction"]
        self.assertIn("只允许修改商品以外的背景和环境", instruction)
        self.assertIn("不得新增、删除、替换或重绘任何商品部件", instruction)
        self.assertIn("Logo", instruction)


if __name__ == "__main__":
    unittest.main()
