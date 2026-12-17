"""python -m unittest tests.test_tools — 외부 요청 없이 격리된 DB에서 확인."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["GEMINI_ENABLED"] = "0"

import db
import llm
from seed.__main__ import load
from tests.threshold import RELATED, UNRELATED


class BoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        for obj, key, value in [(db, "DB_PATH", Path(cls.tmp.name) / "test.db"),
                                (llm, "LOG", Path(cls.tmp.name) / "events.jsonl"),
                                (llm, "ENABLED", False)]:
            mock = patch.object(obj, key, value)
            mock.start()
            cls.addClassCleanup(mock.stop)
        load()
        from app import app
        app.testing = True
        cls.client = app.test_client()

    def test_scenarios(self):
        cases = [
            ("rag/ask", {"question": RELATED[0]}),
            ("agent/run", {"message": RELATED[1]}),
            ("agent/run", {"message": "6번 게시글의 댓글 흐름을 요약해줘"}),
            ("rag/ask", {"question": UNRELATED[0]}),
            ("agent/run", {"message": "9999번 게시글의 댓글을 요약해줘"}),
        ]
        outputs = []
        for path, data in cases:
            reply = self.client.post("/api/" + path, json=data)
            self.assertEqual(reply.status_code, 200)
            outputs.append(reply.json)
            print(json.dumps([data, reply.json], ensure_ascii=False))
        rag, review, summary, missing, failure = outputs
        self.assertEqual(rag["sources"][0]["id"], 1)
        self.assertTrue(review["likely"])
        self.assertEqual(review["tools"], ["detect_duplicate", "get_post", "suggest_tags"])
        self.assertTrue(review["suggestion"]["tags"])
        self.assertIn("댓글 6개", summary["answer"])
        self.assertFalse(missing["grounded"])
        self.assertIn("9999", failure["answer"])

    def test_mcp(self):
        from mcp_server import mcp

        async def check():
            result = await mcp.call_tool("search_posts", {"tag": "TCP", "keyword": "SYN"})
            self.assertEqual(json.loads(result[0].text)["data"][0]["id"], 7)
            result = await mcp.call_tool("get_post", {"post_id": 9999})
            self.assertFalse(json.loads(result[0].text)["ok"])
        asyncio.run(check())

    def test_review_feedback(self):
        """실제 MCP 서버가 읽은 본문이 두 번째 모델 입력에 전달되는지 확인한다."""
        from google.genai import types
        from types import SimpleNamespace
        from agent.runner import run

        def respond(task, history, config):
            self.assertEqual(task, "review")
            self.assertTrue(config["automatic_function_calling"]["disable"])
            if len(history) == 1:
                call = types.FunctionCall(name="get_post", args={"post_id": 2}, id="read-2")
                content = types.ModelContent(parts=[types.Part(function_call=call)])
                return SimpleNamespace(function_calls=[call], candidates=[SimpleNamespace(content=content)])
            observed = history[-1].parts[0].function_response
            self.assertEqual(observed.id, "read-2")
            self.assertIn("TLB", observed.response["body"])
            verdict = dict(duplicate=True, reason="2번 글과 같은 질문", title="문맥 교환 비용", tags=["OS"])
            return SimpleNamespace(function_calls=[types.FunctionCall(name="finish_review", args=verdict)])

        with patch.object(llm, "remaining", return_value=3), patch.object(llm, "_request", respond):
            result = run(RELATED[1], action="detect_duplicate")
        self.assertEqual(result["read_ids"], [2])
        self.assertEqual(result["tools"], ["detect_duplicate", "get_post"])
        self.assertEqual(result["suggestion"]["tags"], ["OS"])
        self.assertEqual(result["warnings"], [])

    def test_flash_lite_mock(self):
        from google.genai import types
        from agent.runner import run
        from types import SimpleNamespace

        def offline(**kwargs):
            self.assertEqual(kwargs["model"], "gemini-3.1-flash-lite")
            config = types.GenerateContentConfig(**kwargs["config"])
            if config.tools:
                self.assertTrue(config.automatic_function_calling.disable)
                return SimpleNamespace(function_calls=[types.FunctionCall(name="ask_board", args={})])
            return SimpleNamespace(text="주소 공간 공유 여부가 다릅니다. [1]")

        with patch.object(llm, "ENABLED", True), patch.object(llm, "LIMIT", 2), \
             patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}), \
             patch("google.genai.Client") as client:
            model = client.return_value.__enter__.return_value.models
            model.generate_content.side_effect = offline
            response = run(RELATED[0])
            self.assertEqual(response["mode"], "gemini-3.1-flash-lite")
            self.assertEqual(model.generate_content.call_count, 2)
            with self.assertRaises(llm.GenerationError):
                llm._reserve()
