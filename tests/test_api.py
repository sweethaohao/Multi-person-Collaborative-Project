import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from assistant.api import app
from assistant.contracts import Query


class ApiTests(unittest.TestCase):
    client = TestClient(app)
    body = dict(course="CS101", term="2026-fall", question="期末怎么算分？")

    def test_health(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")

    def test_unavailable(self):
        with patch.object(app.state, "supervisor", None):
            self.assertEqual(self.client.post("/ask", json=self.body).status_code, 503)

    def test_invalid(self):
        for change in [{"course": "../"}, {"question": " "}, {"student_id": "demo"}]:
            self.assertEqual(self.client.post("/ask", json=self.body | change).status_code, 422)

    def test_delegate(self):
        with patch.object(app.state, "supervisor") as supervisor:
            supervisor.return_value = {"answer": "未查到", "references": []}
            response = self.client.post("/ask", json=self.body)
            self.assertEqual(response.json(), supervisor.return_value)
            supervisor.assert_called_once_with(Query(**self.body))

