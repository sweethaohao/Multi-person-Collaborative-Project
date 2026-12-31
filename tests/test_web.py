import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from assistant.api import app
from assistant.understand.agent import run


class WebTests(unittest.TestCase):
    client = TestClient(app)
    mixed = "期末占多少，复习哪几页？"

    def test_both_routes(self):
        for source in ("slides", "syllabus"):
            reply = json.dumps(dict(intent="lookup", sources=[source], keywords=["期末"]))
            plan = run(self.mixed, model=lambda _: reply)
            self.assertEqual(set(plan.sources), {"slides", "syllabus"})

    def test_home(self):
        self.assertIn("知页", self.client.get("/").text)

    @patch("assistant.supervisor.skills.audit")
    def test_offline(self, audit):
        data = self.client.post("/web/ask", json=dict(
            course="CS101", term="2026-fall", question=self.mixed)).json()
        self.assertIn("40%", data["answer"])
        self.assertTrue(any("/slides/" in ref for ref in data["references"]))
        self.assertEqual(set(data["excerpts"]), set(data["references"]))
        self.assertEqual([s["agent"] for s in data["steps"]], ["A1", "A2", "A3", "A4", "A0"])
