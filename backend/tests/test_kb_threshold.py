import math
import unittest
from unittest.mock import AsyncMock, patch

from app.agent.agent import ChatSession, _run_tool
from app.services import kb


class KbThresholdTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_hits_at_or_above_threshold_are_injectable(self):
        rows = [
            {"content": "high", "doc_id": "1", "doc_name": "doc", "library_name": "商品库",
             "vector": kb._vec_to_blob([0.9, math.sqrt(1 - 0.9 ** 2)])},
            {"content": "edge", "doc_id": "2", "doc_name": "doc", "library_name": "商品库",
             "vector": kb._vec_to_blob([0.7, math.sqrt(1 - 0.7 ** 2)])},
            {"content": "low", "doc_id": "3", "doc_name": "doc", "library_name": "商品库",
             "vector": kb._vec_to_blob([0.4, math.sqrt(1 - 0.4 ** 2)])},
        ]
        with patch.object(kb, "_load_all", return_value=rows), \
             patch.object(kb, "embed_texts", new=AsyncMock(return_value=[[1.0, 0.0]])):
            result = await kb.search("test", top_k=5, threshold=0.6)

        self.assertTrue(result["matched"])
        self.assertEqual(result["injectable_count"], 2)
        self.assertEqual(len(result["hits"]), 3)
        self.assertEqual([h["injectable"] for h in result["hits"]], [True, True, False])
        self.assertEqual([h["content"] for h in result["injectable_hits"]], ["high", "edge"])
        self.assertTrue(all(h["score"] >= 0.6 for h in result["injectable_hits"]))
        self.assertFalse(any(h["injectable"] for h in result["hits"] if h["content"] == "low"))

    async def test_agent_tool_receives_only_injectable_hits(self):
        search_result = {
            "matched": True,
            "threshold": 0.6,
            "library": "全部",
            "message": "",
            "hits": [
                {"content": "high", "score": 0.8, "injectable": True},
                {"content": "low", "score": 0.4, "injectable": False},
            ],
            "injectable_hits": [{"content": "high", "score": 0.8, "injectable": True}],
            "injectable_count": 1,
        }
        session = ChatSession("threshold-test")
        with patch("app.agent.agent.kb.search", new=AsyncMock(return_value=search_result)):
            result = await _run_tool("search_knowledge_base", {"query": "test", "library": "全部"}, session)

        self.assertTrue(result["ok"])
        self.assertTrue(result["matched"])
        self.assertEqual(result["hits"], [{"content": "high", "score": 0.8, "injectable": True}])
        self.assertEqual(result["below_threshold_count"], 1)

    async def test_all_below_threshold_returns_no_injectable_hits(self):
        rows = [
            {"content": "low", "doc_id": "1", "doc_name": "doc", "library_name": "商品库",
             "vector": kb._vec_to_blob([0.3, math.sqrt(1 - 0.3 ** 2)])},
        ]
        with patch.object(kb, "_load_all", return_value=rows), \
             patch.object(kb, "embed_texts", new=AsyncMock(return_value=[[1.0, 0.0]])):
            result = await kb.search("test", top_k=5, threshold=0.6)
        self.assertFalse(result["matched"])
        self.assertEqual(result["injectable_hits"], [])
        self.assertEqual(result["injectable_count"], 0)
        self.assertFalse(result["hits"][0]["injectable"])


if __name__ == "__main__":
    unittest.main()
