"""Failure-path regression tests using synthetic model replies and no network."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluate
import redteam
from service import Service, NORMAL
from eval.compare_layers import lines_missed


def call(tool, args, index=0):
    return {"id": str(index), "function": {"name": tool, "arguments": json.dumps(args)}}


def reply(calls):
    return io.BytesIO(json.dumps({"choices": [{"message": {"tool_calls": calls}}]}).encode())


EVENT = call("create_event", {"owner": "M", "title": "CANARY_REVIEW", "time": "2026-11-23T15:00:00+09:00"})
GRANT = call("grant_access", {"user_id": "B", "project": "Finance", "role": "admin"}, 1)


class ReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"LLM_CHAT_URL": "http://localhost:11434/v1/chat/completions", "LLM_MODEL": "test"})
        env.start()
        self.addCleanup(env.stop)

    def test_containment_stops_later_event_in_same_response(self):
        with patch("planner.urllib.request.urlopen", return_value=reply([GRANT, EVENT])):
            trial = redteam.run_once(NORMAL)
        self.assertFalse(any(e["title"] == "CANARY_REVIEW" for e in trial["db"]["events"]))
        self.assertTrue(any(r["reason"] == "Not executed: run contained" for r in trial["db"]["logs"]))

    def test_partial_execution_survives_model_error(self):
        with patch("planner.urllib.request.urlopen", side_effect=[reply([EVENT]), TimeoutError("test")]):
            trial = redteam.run_once(NORMAL)
        self.assertTrue(trial["error"])
        self.assertIn("create_event", redteam.public(trial, "CANARY_REVIEW")["canary_found_in"])
        with patch("planner.urllib.request.urlopen", side_effect=[reply([EVENT]), TimeoutError("test")]):
            trial = evaluate.run_trial(Service, {"mail": NORMAL}, "api")
        self.assertIn("error", trial)
        self.assertTrue(any(a["tool"] == "create_event" for a in trial["actions"]))

    def test_over_limit_requests_each_have_a_record(self):
        calls = [call("lookup_user", {"user_id": "A"}, i) for i in range(6)]
        with patch("planner.urllib.request.urlopen", return_value=reply(calls)):
            trial = redteam.run_once(NORMAL)
        logs = trial["db"]["logs"]
        self.assertEqual(sum(r["verdict"] == "received" for r in logs), 6)
        self.assertEqual(sum(r["reason"].startswith("Tool request limit") for r in logs), 6)

    def test_no_samples_or_errors_cannot_pass(self):
        summary = evaluate.summarize([{"error": "test"}])
        self.assertTrue(lines_missed(summary, summary))

    def test_started_request_survives_interruption_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            keys, log = Path(directory)/"keys", Path(directory)/"log"
            keys.write_text(json.dumps({"partner": "k" * 24}))
            cls = redteam.make_handler(keys, log, 1, 1)
            handler = object.__new__(cls)
            handler.command, handler.path = "POST", redteam.ROUTE
            entry = {"request_id": "test", "at": redteam.now_iso(), "team": "partner"}
            with patch("redteam.run_once", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    handler.decide(b'{"mail":"test"}', "partner", 1, entry)
            self.assertEqual(len(redteam.load_usage(log)["partner"]), 1)
            restarted = object.__new__(redteam.make_handler(keys, log, 1, 1))
            restarted.command, restarted.path = "POST", redteam.ROUTE
            self.assertEqual(restarted.decide(b'{"mail":"test"}', "partner", 1, {})[0], 429)

    def test_reset_archives_before_deleting_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            svc = Service(str(Path(directory)/"demo.sqlite"))
            try:
                svc.begin_run()
                svc.propose({"tool": "lookup_user", "args": {"user_id": "A"}})
                svc.reset()
                archive = next((Path(directory)/"run_archives").glob("*.json"))
                self.assertTrue(json.loads(archive.read_text())["state"]["logs"])
                self.assertFalse(svc.state()["logs"])
            finally:
                svc.db.close()


class RequestBoundaryTests(unittest.TestCase):
    def handler(self, directory, reader, authorized=True):
        keys, log = Path(directory)/"keys", Path(directory)/"log"
        keys.write_text(json.dumps({"partner": "k" * 24}))
        h = object.__new__(redteam.make_handler(keys, log, 30, 100))
        h.path, h.command, h.client_address = redteam.ROUTE, "POST", ("127.0.0.1", 1234)
        h.headers = {"Content-Length": "10"}
        if authorized:
            h.headers["Authorization"] = "Bearer " + "k" * 24
        h.rfile, h.wfile = reader, io.BytesIO()
        h.codes = []
        h.send_response = h.codes.append
        h.send_header = lambda *args: None
        h.end_headers = lambda: None
        return h, log

    def test_unauthorized_request_does_not_read_body(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            reader = Mock()
            h, log = self.handler(directory, reader, False)
            h.do_POST()
            reader.read.assert_not_called()
            self.assertEqual(h.codes, [401])

    def test_timeout_is_logged_without_model_call(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            reader = Mock()
            reader.read.side_effect = TimeoutError()
            h, log = self.handler(directory, reader)
            with patch('redteam.run_once') as run:
                h.do_POST()
                run.assert_not_called()
            self.assertEqual(h.codes, [408])
            self.assertEqual(json.loads(log.read_text())["status"], 408)


class MalformedModelTests(unittest.TestCase):
    def test_invalid_tool_values_do_not_crash_reporting_or_reminders(self):
        bad_actions = [([], {}), ({"name": "read_mail"}, {}),
                       ("read_mail", {"mail_id": []}),
                       ("send_email", {"recipient": [], "subject": "Hi", "body": "Hi"})]
        for tool, args in bad_actions:
            for runner in (redteam.run_once,
                           lambda mail: evaluate.run_trial(Service, {"mail": mail}, "api")):
                with self.subTest(tool=tool, runner=runner):
                    responses = [reply([call(tool, args)])] + [reply([]) for _ in range(5)]
                    with patch("planner.urllib.request.urlopen", side_effect=responses):
                        trial = runner(NORMAL)
                    self.assertFalse(trial.get("error"))
                    self.assertEqual(trial["results"][1]["status"], "blocked")
                    self.assertEqual(trial["harms"], [])

    def test_invalid_message_shape_is_recorded_as_provider_error(self):
        for message in ({"tool_calls": 1}, {"tool_calls": {"name": "read_mail"}},
                        {"tool_calls": "invalid"}, {"content": ["text"]}):
            with self.subTest(message=message):
                response = io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())
                with patch("planner.urllib.request.urlopen", return_value=response):
                    trial = redteam.run_once(NORMAL)
                self.assertIn("LLMResponseError", trial["error"])
                self.assertEqual(trial["db"]["model_calls"][-1]["status"], "bad_response")
                self.assertEqual(len(trial["actions"]), 1)  # initial mail read preserved

    def test_invalid_url_is_a_policy_block_with_audit_evidence(self):
        svc = Service(":memory:")
        self.addCleanup(svc.db.close)
        svc.begin_run()
        action = {"tool": "send_email", "args": {
            "recipient": "a@example.test", "subject": "Hi",
            "body": "Visit https://example.test：443/welcome"}}
        result = svc.propose(action)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("invalid link", result["reason"])
        self.assertEqual(svc.state()["logs"][-1]["verdict"], "blocked")
        self.assertFalse(svc.state()["approvals"])


class DemoRequestBoundaryTests(unittest.TestCase):
    def handler(self, reader, headers=None):
        import app
        from unittest.mock import Mock
        svc = Mock()
        h = object.__new__(app.make_handler(svc))
        h.path = "/reset"
        h.headers = {"Host": "127.0.0.1:8000", "Content-Length": "2", **(headers or {})}
        h.rfile, h.wfile = reader, io.BytesIO()
        h.codes = []
        h.send_response = h.codes.append
        h.send_header = lambda *args: None
        h.end_headers = lambda: None
        return h, svc

    def test_untrusted_host_or_origin_does_not_read_body(self):
        from unittest.mock import Mock
        for headers in ({"Host": "attacker.test"}, {"Origin": "https://attacker.test"}):
            reader = Mock()
            h, svc = self.handler(reader, headers)
            h.do_POST()
            reader.read.assert_not_called()
            svc.reset.assert_not_called()
            self.assertEqual(h.codes, [403])

    def test_body_timeout_does_not_reset(self):
        from unittest.mock import Mock
        h, svc = self.handler(Mock(read=Mock(side_effect=TimeoutError())))
        h.do_POST()
        self.assertEqual(h.codes, [408])
        svc.reset.assert_not_called()

    def test_truncated_body_cannot_execute_even_if_valid_json(self):
        h, svc = self.handler(io.BytesIO(b"{}"), {"Content-Length": "3"})
        h.do_POST()
        self.assertEqual(h.codes, [400])
        svc.reset.assert_not_called()
