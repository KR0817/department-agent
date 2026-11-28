import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_knowledge_routing import evaluate_reply


PUBLICATION = "https://example.org/publication"
OTHER_PUBLICATION = "https://example.org/another-publication"
EXPECTED = {
    "answer_contains": ["eye care", "oral care"],
    "sources": [
        {"url": PUBLICATION, "section_contains": "Eye"},
        {"url": PUBLICATION, "section_contains": "Mouth"},
    ],
}
EYE = {"source_url": PUBLICATION, "section": "2. Eye"}
MOUTH = {"source_url": PUBLICATION, "section": "3. Mouth"}
LOCAL = {
    "status": "answered",
    "origin": "knowledge_base",
    "model": None,
    "answer": "Information on eye care and oral care.",
    "sources": [MOUTH, EYE],
}
MISS = {
    "status": "public_question_required",
    "origin": None,
    "model": None,
    "answer": "",
    "sources": [],
    "reason": "public_topic_required",
}


@contextmanager
def workbench(responses):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            received.append(("GET", self.path, None))
            self.send_response(200 if self.path == "/" else 404)
            self.send_header("Set-Cookie", "synthetic_session=offline; Path=/")
            self.end_headers()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(("POST", self.path, body))
            if self.path != "/api/department/knowledge/ask":
                status, payload = 404, {}
            elif self.headers.get("Cookie") != "synthetic_session=offline":
                status, payload = 403, {}
            else:
                status, payload = responses[body["question"]]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield server.server_port, received
        finally:
            server.shutdown()
            thread.join()


def run_cli(port, cases):
    with tempfile.TemporaryDirectory() as temp:
        case_file = Path(temp) / "suite.json"
        output = Path(temp) / "receipt.json"
        suite = {"expectations": {"care": EXPECTED}, "cases": cases}
        case_file.write_text(json.dumps(suite), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/check_knowledge_routing.py"),
             "--port", str(port), "--cases", str(case_file), "--output", str(output)],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        )
        if not output.is_file():
            raise AssertionError(f"Runner did not write a receipt: {result.stderr}")
        return result.returncode, json.loads(output.read_text(encoding="utf-8"))


class KnowledgeRoutingCheckTests(unittest.TestCase):
    def test_cli_checks_local_hit_and_miss_without_model_permission(self):
        cases = [
            {"id": "hit", "question": "Local test topic?", "expect": "care"},
            {"id": "miss", "question": "Unmatched test topic?", "expect": "unmatched"},
        ]
        with workbench({cases[0]["question"]: (200, LOCAL), cases[1]["question"]: (200, MISS)}) as (port, received):
            code, receipt = run_cli(port, cases)
        self.assertEqual(code, 0, receipt)
        self.assertIs(receipt["passed"], True)
        self.assertEqual([row["id"] for row in receipt["cases"]], ["hit", "miss"])
        for row in receipt["cases"]:
            self.assertIs(row["passed"], True)
            self.assertEqual(row["errors"], [])
        self.assertEqual(received[0], ("GET", "/", None))
        self.assertEqual(len(received), len(cases) + 1)
        for (method, path, body), case in zip(received[1:], cases):
            self.assertEqual((method, path), ("POST", "/api/department/knowledge/ask"))
            self.assertEqual(body["question"], case["question"])
            self.assertIs(body["public_question"], False)

    def test_local_answer_requires_origin_anchors_and_distinct_source_sections(self):
        changes = {
            "external origin": {"origin": "model"},
            "model set": {"model": "synthetic-model"},
            "missing answer anchor": {"answer": "Information on eye care."},
            "wrong publication": {"sources": [EYE, {**MOUTH, "source_url": OTHER_PUBLICATION}]},
            "missing section": {"sources": [EYE]},
            "one card claiming both sections": {"sources": [{**EYE, "section": "Eye and Mouth"}]},
            "duplicated section": {"sources": [EYE, MOUTH, EYE]},
            "extra publication": {"sources": [EYE, MOUTH, {**MOUTH, "source_url": OTHER_PUBLICATION}]},
            "malformed sources": {"sources": [{}]},
        }
        for label, changed in changes.items():
            with self.subTest(label=label):
                self.assertTrue(evaluate_reply({**LOCAL, **changed}, EXPECTED))

    def test_only_an_explicit_permission_gated_miss_counts_as_unmatched(self):
        for reply in (
            {**MISS, "status": "error"}, {**MISS, "model": "synthetic-model"},
            {**MISS, "origin": "knowledge_base"}, {**MISS, "answer": "API unavailable"},
            {**MISS, "sources": [EYE]}, {**MISS, "sources": {}},
            {**MISS, "reason": "urgent_care"}, {**MISS, "reason": "private_or_case_input"},
            {key: value for key, value in MISS.items() if key != "reason"},
            {key: value for key, value in MISS.items() if key != "origin"},
            None,
        ):
            with self.subTest(reply=reply):
                self.assertTrue(evaluate_reply(reply, None))

    def test_cli_reports_transport_and_decoding_failures_as_failed_cases(self):
        cases = [
            {"id": "http", "question": "HTTP error?", "expect": "unmatched"},
            {"id": "json", "question": "Broken JSON?", "expect": "unmatched"},
            {"id": "valid", "question": "Real miss?", "expect": "unmatched"},
        ]
        replies = {"HTTP error?": (503, MISS), "Broken JSON?": (200, b"{"), "Real miss?": (200, MISS)}
        with workbench(replies) as (port, _):
            code, receipt = run_cli(port, cases)
        self.assertNotEqual(code, 0)
        self.assertIs(receipt["passed"], False)
        rows = {row["id"]: row for row in receipt["cases"]}
        for failed in ("http", "json"):
            self.assertIs(rows[failed]["passed"], False)
            self.assertTrue(rows[failed]["errors"])
        self.assertIs(rows["valid"]["passed"], True)


if __name__ == "__main__":
    unittest.main()
