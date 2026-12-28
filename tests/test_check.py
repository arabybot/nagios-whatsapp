"""check_whatsapp as a monitoring system calls it, against a stand-in for Meta's Graph API."""
import copy
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlparse

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "check_whatsapp"
TOKEN = "EAAB" + "x" * 40
PHONE, ACCOUNT = "106540352242922", "102290129340398"


def part(kind, state="AVAILABLE", **more):
    return dict({"entity_type": kind, "id": "1", "can_send_message": state}, **more)


GOOD = {
    "display_phone_number": "+20 100 123 4567", "verified_name": "متجر النيل | Nile", "status": "CONNECTED", "quality_rating": "GREEN",
    "whatsapp_business_manager_messaging_limit": "TIER_2K", "id": PHONE,
    "health_status": {"can_send_message": "AVAILABLE", "entities": [part("PHONE_NUMBER"), part("WABA"), part("BUSINESS"), part("APP")]},
}


def template(name, status="APPROVED", language="ar", category="UTILITY", score="GREEN"):
    return {"name": name, "status": status, "language": language, "category": category, "quality_score": {"score": score}, "id": "9"}


class Meta(http.server.BaseHTTPRequestHandler):
    phone, templates, refuse, got = {}, [], {}, []

    def do_GET(self):
        url = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        self.got.append((url.path, query, self.headers["Authorization"]))
        what = "templates" if url.path.endswith("/message_templates") else "phone"
        status, answer = 200, self.phone
        if what in self.refuse:
            status, answer = self.refuse[what]
        elif what == "templates":
            start = int(query.get("after", 0))
            page = self.templates[start : start + 2]
            answer = {"data": page, "paging": {"cursors": {"after": str(start + 2)}}}
            if start + 2 < len(self.templates):
                answer["paging"]["next"] = "https://graph.facebook.com/next"
        body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "http://127.0.0.1:%d/elsewhere" % self.server.server_address[1])
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Meta)
        cls.api = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Meta.phone, Meta.templates, Meta.refuse, Meta.got = copy.deepcopy(GOOD), [], {}, []
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.token = self.write(TOKEN + "\n", 0o600)

    def write(self, text, mode):
        path = os.path.join(self.folder.name, "token%o" % mode)
        pathlib.Path(path).write_text(text)
        os.chmod(path, mode)

        return path

    def run_check(self, *arguments, token=None, api=None, environment=None):
        command = [sys.executable, str(SCRIPT), "--phone-id", PHONE, "--token-file", token or self.token, "--api", api or self.api, *arguments]
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, env=dict(os.environ, **(environment or {})))
        self.assertEqual(b"", done.stderr)
        self.assertNotIn(TOKEN.encode(), done.stdout)

        return done.returncode, done.stdout.decode()

    def expect(self, state, words, *arguments, **more):
        code, text = self.run_check(*arguments, **more)
        first = text.splitlines()[0]
        self.assertEqual(state, code, text)
        self.assertTrue(first.startswith("WHATSAPP %s - " % ("OK", "WARNING", "CRITICAL", "UNKNOWN")[state]), text)
        self.assertLessEqual(first.count("|"), 1)
        for word in [words] if isinstance(words, str) else words:
            self.assertIn(word, text)

        return text

    def blocked(self, kind, state, **more):
        for entity in Meta.phone["health_status"]["entities"]:
            if entity["entity_type"] == kind:
                entity.update(can_send_message=state, **more)
        Meta.phone["health_status"]["can_send_message"] = state

    def test_a_healthy_number(self):
        text = self.expect(0, ["+20 100 123 4567 (متجر النيل / Nile): connected, quality green, up to 2,000 customers a day | quality=3;;;1;3 daily_limit=2000 time="])
        self.assertEqual(1, len(text.splitlines()))
        path, query, sent = Meta.got[0]
        self.assertEqual("/v27.0/" + PHONE, path)
        self.assertEqual("Bearer " + TOKEN, sent)
        self.assertNotIn("access_token", query)

    def test_a_blocked_account_says_why_and_what_to_do(self):
        self.blocked("WABA", "BLOCKED", errors=[{"error_code": 141006, "error_description": "There is an error with your payment method.", "possible_solution": "Add a | payment method."}])
        text = self.expect(2, ["the WhatsApp account cannot send: There is an error with your payment method |", "\nWhat Meta advises: Add a / payment method."])
        self.assertEqual(2, len(text.splitlines()))

    def test_a_limited_number(self):
        self.blocked("PHONE_NUMBER", "LIMITED", additional_info=["Your display name has not been approved yet."])
        self.expect(1, "the number sends with a limit: Your display name has not been approved yet")

    def test_calls_that_are_off_are_not_a_problem(self):
        Meta.phone["health_status"]["can_send_message"] = "BLOCKED"
        Meta.phone["health_status"]["entities"][0].update(can_receive_call_sip="BLOCKED", errors=[{"error_code": 138024, "error_description": "SIP is not enabled"}])
        self.expect(0, "connected")

    def test_states_of_the_number(self):
        for status, state in (("DISCONNECTED", 2), ("RESTRICTED", 2), ("FLAGGED", 1), ("RATE_LIMITED", 1), ("PENDING", 1), ("SOMETHING_NEW", 1)):
            Meta.phone["status"] = status
            self.expect(state, "the number is " + status.lower().split("_")[0])

    def test_quality(self):
        Meta.phone["quality_rating"] = "YELLOW"
        self.expect(1, ["quality is yellow", "quality=2;"])
        self.expect(0, "quality yellow", "--ignore-yellow")
        Meta.phone["quality_rating"] = "RED"
        self.expect(2, "quality is red", "--ignore-yellow")
        Meta.phone["quality_rating"] = "NA"
        self.assertNotIn("quality", self.expect(0, "connected, up to"))

    def test_the_daily_limit(self):
        self.expect(1, "the limit is 2,000 customers a day, below 10,000", "--minimum-limit", "10000")
        for told, seen in (("TIER_250", "daily_limit=250"), ("TIER_100K", "daily_limit=100000")):
            Meta.phone["whatsapp_business_manager_messaging_limit"] = told
            self.expect(0, seen)
        Meta.phone["whatsapp_business_manager_messaging_limit"] = "TIER_UNLIMITED"
        self.assertNotIn("daily_limit", self.expect(0, "connected", "--minimum-limit", "10000"))

    def test_an_answer_with_little_in_it(self):
        Meta.phone = {"id": PHONE}
        self.expect(0, PHONE)

    def test_templates_that_meta_stopped(self):
        Meta.templates = [template("a"), template("b"), template("order_ready", "PAUSED"), template("c", "REJECTED"), template("d", "DISABLED", "en_US")]
        self.expect(1, ["Meta stopped 2 templates: d/en_US, order_ready/ar", "templates_approved=2 templates_stopped=2 templates_rejected=1"], "--account-id", ACCOUNT)
        self.assertEqual(3, sum(path.endswith("/message_templates") for path, _, _ in Meta.got))
        self.assertTrue(all(sent == "Bearer " + TOKEN for _, _, sent in Meta.got))

    def test_the_templates_you_need(self):
        Meta.templates = [template("order_ready"), template("order_ready", language="en"), template("other", "PAUSED")]
        ask = ["--account-id", ACCOUNT, "--template"]
        self.expect(0, "2 approved templates", *ask, "order_ready=UTILITY")
        Meta.templates[0]["category"] = "MARKETING"
        self.expect(1, "template order_ready/ar became marketing, not utility", *ask, "order_ready=UTILITY")
        self.expect(0, "connected", *ask, "order_ready/en=UTILITY")
        self.expect(2, "template order_ready/fr does not exist", *ask, "order_ready/fr")
        Meta.templates[1]["status"] = "PAUSED"
        self.expect(2, "template order_ready/en is paused", *ask, "order_ready", "--template", "other")
        Meta.templates[1]["status"] = "PENDING"
        self.expect(1, "template order_ready/en waits for Meta's review", *ask, "order_ready")
        Meta.templates[1].update(status="APPROVED", quality_score={"score": "RED"})
        self.expect(1, "template order_ready/en has a red quality", *ask, "order_ready")

    def test_the_worst_state_comes_first(self):
        Meta.phone.update(quality_rating="YELLOW", status="RESTRICTED")
        self.expect(2, ": the number is restricted, quality is yellow |")

    def test_templates_that_cannot_be_read(self):
        Meta.refuse = {"templates": (400, {"error": {"message": "Unsupported get request.", "code": 100}})}
        self.expect(3, "templates: Meta refused the question (100): Unsupported get request", "--account-id", ACCOUNT)
        Meta.phone["quality_rating"] = "RED"
        self.expect(2, "quality is red", "--account-id", ACCOUNT)

    def test_a_refused_token_is_not_repeated(self):
        Meta.refuse = {"phone": (401, {"error": {"message": "Malformed access token " + TOKEN, "code": 190}})}
        self.expect(3, "Meta refused the question (190): Malformed access token ***. Make a new token")

    def test_answers_that_make_no_sense(self):
        for answer in ((200, b"<html>"), (200, []), (502, b"Bad gateway"), (400, {"error": "x"}), (302, {})):
            Meta.refuse = {"phone": answer}
            self.expect(3, "Meta")
        self.assertFalse([path for path, _, _ in Meta.got if "elsewhere" in path])
        Meta.refuse = {"phone": (200, {"health_status": "x"})}
        self.expect(3, "the check itself failed (AttributeError)")

    def test_nobody_answers(self):
        self.expect(3, "no answer from Meta", api="http://127.0.0.1:9")

    def test_the_token_file(self):
        self.expect(3, "chmod 640", token=self.write(TOKEN, 0o644))
        self.expect(3, "one access token and nothing else", token=self.write("a b", 0o600))
        self.expect(3, "cannot be read", token="/nowhere")

    def test_wrong_options_are_unknown(self):
        for arguments, words in ((["--phone-id", "+201001234567"], "is not an ID"), (["--template", "a"], "--template needs --account-id"), (["--nonsense"], "unrecognized arguments"),
                                 (["--account-id", ACCOUNT, "--template", "A b"], "is not NAME"), (["--api", "http://graph.facebook.com"], "https://")):
            self.expect(3, words, *arguments)

    def test_a_system_without_a_locale(self):
        self.expect(0, "متجر النيل / Nile): connected", environment={"LC_ALL": "C", "PYTHONIOENCODING": "ascii"})
        self.expect(3, "is not NAME", "--account-id", ACCOUNT, "--template", "طلب", environment={"LC_ALL": "C", "PYTHONIOENCODING": "ascii"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
