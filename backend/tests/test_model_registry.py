import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.config import Settings, settings
from app.services import llm
from app.services.model_registry import ModelCatalog, ModelConfigError


class ModelCatalogTests(unittest.TestCase):
    def test_legacy_default_and_builtin_models(self):
        cfg = Settings(
            _env_file=None,
            llm_model="deepseek-v4-flash",
            deepseek_api_key="",
            deepseek_models="deepseek-chat",
            openai_models="gpt-4.1-mini",
            dashscope_models="qwen-plus",
            moonshot_models="moonshot-v1-8k",
            zhipu_models="glm-4-flash",
            siliconflow_models="deepseek-ai/DeepSeek-V3",
            custom_llm_models="",
        )
        catalog = ModelCatalog(cfg)
        ids = [m.id for m in catalog.models]
        self.assertIn("deepseek:deepseek-v4-flash", ids)
        self.assertIn("deepseek:deepseek-chat", ids)
        self.assertIn("openai:gpt-4.1-mini", ids)
        self.assertIn("qwen:qwen-plus", ids)
        self.assertEqual(catalog.default_spec.id, "deepseek:deepseek-v4-flash")
        self.assertFalse(catalog.default_spec.configured)

    def test_qwen_reuses_image_api_key(self):
        cfg = Settings(
            _env_file=None,
            image_api_key="dashscope-shared-key",
            dashscope_api_key="",
            dashscope_models="qwen-plus,qwen-max",
        )
        catalog = ModelCatalog(cfg)
        qwen = catalog.resolve("qwen:qwen-plus")
        self.assertTrue(qwen.configured)
        self.assertEqual(qwen.api_key, "dashscope-shared-key")
        self.assertEqual(qwen.missing_config, ())

    def test_provider_resolution_and_missing_key(self):
        cfg = Settings(
            _env_file=None,
            llm_model="openai:gpt-4.1-mini",
            openai_api_key="openai-test-key",
            openai_models="gpt-4.1-mini,gpt-4.1",
            moonshot_api_key="",
        )
        catalog = ModelCatalog(cfg)
        self.assertEqual(catalog.resolve().id, "openai:gpt-4.1-mini")
        self.assertEqual(catalog.resolve("gpt-4.1").id, "openai:gpt-4.1")
        with self.assertRaises(ModelConfigError) as ctx:
            catalog.resolve("moonshot:moonshot-v1-8k")
        self.assertIn("MOONSHOT_API_KEY", str(ctx.exception))

    def test_custom_openai_compatible_provider(self):
        cfg = Settings(
            _env_file=None,
            custom_llm_api_key="custom-key",
            custom_llm_base_url="http://127.0.0.1:11434/v1/",
            custom_llm_models="local-a,local-b",
            custom_llm_label="本地模型",
        )
        catalog = ModelCatalog(cfg)
        spec = catalog.resolve("custom:local-b")
        self.assertEqual(spec.provider_label, "本地模型")
        self.assertEqual(spec.base_url, "http://127.0.0.1:11434/v1")
        self.assertTrue(spec.configured)

    def test_prefixed_default_can_add_provider_model_and_unknown_default_does_not_crash_catalog(self):
        cfg = Settings(
            _env_file=None,
            llm_model="openai:gpt-4o",
            openai_api_key="openai-test-key",
            openai_models="gpt-4.1-mini",
        )
        catalog = ModelCatalog(cfg)
        self.assertEqual(catalog.resolve().id, "openai:gpt-4o")
        self.assertTrue(catalog.resolve().configured)

        bad_cfg = Settings(_env_file=None, llm_model="unknown:model")
        bad_catalog = ModelCatalog(bad_cfg)
        self.assertNotIn("unknown:model", [m.id for m in bad_catalog.models])
        self.assertEqual(bad_catalog.public_payload()["default_model_id"], bad_catalog.models[0].id)
        with self.assertRaises(ModelConfigError):
            bad_catalog.resolve()

    def test_public_payload_never_contains_api_key(self):
        cfg = Settings(
            _env_file=None,
            deepseek_api_key="very-secret-deepseek-key",
            openai_api_key="very-secret-openai-key",
        )
        payload = json.dumps(ModelCatalog(cfg).public_payload(), ensure_ascii=False)
        self.assertNotIn("very-secret-deepseek-key", payload)
        self.assertNotIn("very-secret-openai-key", payload)


class _FakeOpenAIHandler(BaseHTTPRequestHandler):
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append({"path": self.path, "body": body})
        response = {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1,
            "model": body.get("model", ""),
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": f"served-by:{self.path}"},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        data = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        return


class LLMRoutingTests(unittest.TestCase):
    def test_selected_provider_uses_its_base_url_and_model(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAIHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        keys = [
            "llm_model", "openai_api_key", "openai_base_url", "openai_models",
            "moonshot_api_key", "moonshot_base_url", "moonshot_models",
        ]
        old = {key: getattr(settings, key) for key in keys}
        old_clients = dict(llm._clients)
        _FakeOpenAIHandler.requests = []
        try:
            settings.llm_model = "openai:test-openai"
            settings.openai_api_key = "openai-key"
            settings.openai_base_url = base + "/openai/v1"
            settings.openai_models = "test-openai"
            settings.moonshot_api_key = "kimi-key"
            settings.moonshot_base_url = base + "/kimi/v1"
            settings.moonshot_models = "test-kimi"
            llm._clients.clear()

            with llm.use_model("openai:test-openai"):
                r1 = llm.chat_completion(
                    [{"role": "user", "content": "hello"}],
                    tools=[{"type": "function", "function": {"name": "ping", "parameters": {"type": "object"}}}],
                )
            r2 = llm.chat_completion(
                [{"role": "user", "content": "hello"}],
                model_id="moonshot:test-kimi",
            )

            self.assertIn("served-by:/openai/v1/chat/completions", r1.choices[0].message.content)
            self.assertIn("served-by:/kimi/v1/chat/completions", r2.choices[0].message.content)
            self.assertEqual(_FakeOpenAIHandler.requests[0]["body"]["model"], "test-openai")
            self.assertIn("tools", _FakeOpenAIHandler.requests[0]["body"])
            self.assertEqual(_FakeOpenAIHandler.requests[1]["body"]["model"], "test-kimi")
        finally:
            for key, value in old.items():
                setattr(settings, key, value)
            llm._clients.clear()
            llm._clients.update(old_clients)
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
