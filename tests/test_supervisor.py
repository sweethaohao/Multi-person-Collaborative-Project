import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient

from assistant.api import app
from assistant.contracts import Claim, Evidence, Plan
from assistant.supervisor.agent import Supervisor
from assistant.supervisor.models import ModelUnavailable, chat


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.file = root / "local/audit.jsonl"
        folder = root / "data/CS101/2026-fall"
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text('{"syllabus":"v2","slides":"v1"}')
        e = Evidence("syllabus", "CS101", "2026-fall", "v2", "sec3", "期末占40%。")
        old = Evidence("syllabus", "CS101", "2025-fall", "v2", "sec3", "期末占60%。")
        self.a = dict(A1=Mock(return_value=Plan("lookup", ("期末",), ("syllabus", "slides"))),
                      A2=Mock(return_value=(old, e)), A3=Mock(side_effect=TimeoutError),
                      A4=Mock(return_value=(Claim(e.quote, (e.ref,)), Claim("猜测", ("fake",)))))
        self.enterContext(patch.object(app.state, "supervisor", Supervisor(self.a, root)))
        self.client = TestClient(app)

    def ask(self, question="期末占比及复习页码"):
        return self.client.post("/ask", json=dict(course="CS101", term="2026-fall",
                                                  question=question, follow_up=True))

    def test_partial(self):
        result = self.ask().json()
        self.assertIn("40%", result["answer"])
        self.assertIn("暂时", result["answer"])
        self.assertNotIn("猜测", result["answer"])
        self.assertEqual(len(self.a["A4"].call_args.args[1]), 1)
        raw = self.file.read_text(encoding="utf8")
        self.assertNotIn("期末占比", raw)
        events = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(len({e["request_id"] for e in events}), 1)
        self.assertTrue(all(e["follow_up"] for e in events))
        self.assertEqual(events[-1]["refs"], result["references"])

    def test_grade(self):
        self.assertEqual(self.ask("我的成绩是多少").json()["answer"], "请登录教务系统查看")
        self.a["A1"].assert_not_called()

    def test_permission(self):
        with patch.dict("assistant.supervisor.agent.RULES", A1=("分类", " ", "合法")):
            self.assertEqual(self.ask().status_code, 503)
        self.a["A1"].assert_not_called()

    def test_no_valid_claim(self):
        self.a["A4"].return_value = (Claim("错误", ()),)
        self.assertEqual(self.ask().json()["references"], [])

    def test_no_agent(self):
        self.a.clear()
        self.assertEqual(self.ask().status_code, 503)


class ModelTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_providers(self):
        def reply(req):
            msg = {"message": {"content": "ok"}}
            if req.url.host == "api.deepseek.com":
                self.assertEqual(req.headers["Authorization"], "Bearer test")
                return httpx.Response(200, json={"choices": [msg]})
            self.assertEqual(req.url.host, "127.0.0.1")
            self.assertNotIn("Authorization", req.headers)
            return httpx.Response(200, json=msg)

        transport = httpx.MockTransport(reply)
        self.assertEqual(chat("demo", transport=transport), "ok")
        os.environ["MODEL_PROVIDER"] = "deepseek"
        with self.assertRaises(ModelUnavailable):
            chat("demo", transport=transport)
        os.environ.update(DEEPSEEK_API_KEY="test", DEEPSEEK_MODEL="demo")
        self.assertEqual(chat("demo", transport=transport), "ok")

    @patch.dict(os.environ, {"MODEL_PROVIDER": "ollama"})
    def test_no_cloud_retry(self):
        send = Mock(side_effect=httpx.ReadTimeout("timeout"))
        with self.assertRaises(ModelUnavailable):
            chat("demo", transport=httpx.MockTransport(send))
        send.assert_called_once()
