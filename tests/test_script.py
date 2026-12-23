"""The script as Nagios and Icinga call it, against a stand-in for ArabyBot's API."""
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "notify_whatsapp"
PROBLEM = {
    "type": "PROBLEM", "host": "web1", "service": "Shop", "state": "CRITICAL", "output": "The shop does\tnot answer\nHTTP 502",
    "time": "2026-12-23 09:10:00", "author": "", "comment": "", "id": "1798010000",
}
TEMPLATE = ["--template", "server_alert"]


class ArabyBot(http.server.BaseHTTPRequestHandler):
    answers, got = [], []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.got.append((self.path, self.headers["Authorization"], body))
        status, answer = self.answers.pop(0) if self.answers else (200, {"success": True})
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/elsewhere")
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())

    do_GET = do_POST

    def log_message(self, *_):
        pass


class Script(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), ArabyBot)
        cls.api = "http://127.0.0.1:%d/v1" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        ArabyBot.answers, ArabyBot.got = [], []
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.key = self.write("key", "abk_test\n", 0o600)

    def write(self, name, text, mode):
        path = os.path.join(self.folder.name, name)
        pathlib.Path(path).write_text(text)
        os.chmod(path, mode)

        return path

    def notify(self, event, *more, to=("+20 100 123 4567",), key=None):
        arguments = ["--key-file", key or self.key, "--api", self.api, *more]
        for phone in to:
            arguments += ["--to", phone]
        for name, text in event.items():
            arguments += ["--" + name, text]
        done = subprocess.run([sys.executable, str(SCRIPT), *arguments], env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"},
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
        self.assertNotIn("abk_test", done.stdout)  # the key never reaches a log

        return done.returncode, done.stdout

    def test_a_problem(self):
        self.assertEqual(self.notify(PROBLEM, *TEMPLATE), (0, "CRITICAL web1: Shop to 2010...567: sent\n"))
        path, key, body = ArabyBot.got[0]
        self.assertEqual((path, key), ("/v1/messages/template", "Bearer abk_test"))
        self.assertRegex(body.pop("reference"), r"^nagios-[0-9a-f]{32}$")
        self.assertEqual(body, {"to": "201001234567", "template": "server_alert", "language": "en", "variables": [
            "CRITICAL web1: Shop", "The shop does not answer; HTTP 502; 2026-12-23 09:10:00"]})

    def test_the_other_events(self):
        for event, head in (
            ({"type": "RECOVERY", "state": "OK"}, "OK web1: Shop"),
            ({"service": "", "state": "DOWN"}, "DOWN web1"),
            ({"service": "$SERVICEDESC$", "state": "DOWN"}, "DOWN web1"),
            ({"type": "ACKNOWLEDGEMENT", "author": "sara", "comment": "on it"}, "Acknowledged web1: Shop"),
            ({"type": "DOWNTIMESTART"}, "Downtime began web1: Shop"),
            ({"type": "FlappingEnd"}, "No longer flapping web1: Shop"),
        ):
            self.notify({**PROBLEM, **event}, *TEMPLATE)
            self.assertEqual(ArabyBot.got[-1][2]["variables"][0], head)
        self.assertTrue(ArabyBot.got[3][2]["variables"][1].startswith("sara: on it; The shop"))

    def test_a_refused_message_is_not_tried_again(self):
        ArabyBot.answers = [(401, {"error_code": "INVALID_KEY", "message_en": "This key does not work."})]
        code, said = self.notify(PROBLEM, *TEMPLATE)
        self.assertEqual((code, len(ArabyBot.got)), (2, 1))
        self.assertIn("INVALID_KEY: This key does not work.", said)

    def test_a_busy_moment_is_tried_again_with_the_same_message(self):
        ArabyBot.answers = [(503, {})]
        self.assertEqual(self.notify(PROBLEM, *TEMPLATE)[0], 0)
        self.assertEqual(len(ArabyBot.got), 2)
        self.assertEqual(ArabyBot.got[0], ArabyBot.got[1])

    def test_a_longer_failure_ends_inside_the_time_nagios_gives(self):
        ArabyBot.answers = [(503, {})] * 9
        code, said = self.notify(PROBLEM, *TEMPLATE)
        self.assertEqual((code, len(ArabyBot.got)), (2, 3))
        self.assertIn("HTTP 503", said)

    def test_an_unconfirmed_message_does_not_go_again(self):
        ArabyBot.answers = [(202, {"error_code": "UNCERTAIN"})]
        code, said = self.notify(PROBLEM, *TEMPLATE)
        self.assertEqual((code, len(ArabyBot.got)), (0, 1))
        self.assertIn("not confirmed yet", said)

    def test_the_key_does_not_follow_a_redirect(self):
        ArabyBot.answers = [(302, {})]
        self.assertEqual(self.notify(PROBLEM, *TEMPLATE)[0], 2)
        self.assertEqual(len(ArabyBot.got), 1)

    def test_a_new_notification_has_a_new_reference(self):
        self.notify(PROBLEM, *TEMPLATE)
        self.notify(PROBLEM, *TEMPLATE)
        self.notify({**PROBLEM, "id": "1798010300"}, *TEMPLATE)
        first, again, later = [body["reference"] for _, _, body in ArabyBot.got]
        self.assertEqual(first, again)
        self.assertNotEqual(first, later)

    def test_the_key_file(self):
        for path, reason in (
            (self.write("open", "abk_test\n", 0o644), "every user of this server can read"),
            (self.write("other", "a password\n", 0o600), "must hold one send key"),
            (self.folder.name + "/none", "cannot be read"),
        ):
            code, said = self.notify(PROBLEM, *TEMPLATE, key=path)
            self.assertEqual(code, 2)
            self.assertIn(reason, said)
            self.assertNotIn("a password", said)
        self.assertEqual(ArabyBot.got, [])

    def test_the_phone(self):
        self.assertIn("no phone", self.notify(PROBLEM, *TEMPLATE, to=("$CONTACTPAGER$",))[1])
        self.assertIn("no phone", self.notify(PROBLEM, *TEMPLATE, to=("",))[1])
        self.assertIn("no phone", self.notify(PROBLEM, *TEMPLATE, to=())[1])
        self.assertIn("not a phone number", self.notify(PROBLEM, *TEMPLATE, to=("sara",))[1])
        self.assertEqual(ArabyBot.got, [])

    def test_several_phones_and_a_plain_text(self):
        self.notify(PROBLEM, "--from", "+20 155 000 0000", to=("00201001234567, 966501234567", "201001234567"))
        self.assertEqual([body["to"] for _, _, body in ArabyBot.got], ["201001234567", "966501234567"])
        path, _, body = ArabyBot.got[0]
        self.assertEqual((path, body["from"]), ("/v1/messages/text", "201550000000"))
        self.assertTrue(body["text"].startswith("CRITICAL web1: Shop\n\nThe shop does not answer; HTTP 502"))

    def test_a_long_output_is_cut(self):
        self.notify({**PROBLEM, "output": "x" * 5000}, *TEMPLATE)
        self.assertEqual(len(ArabyBot.got[0][2]["variables"][1]), 600)

    def test_arabic_and_text_that_looks_like_an_option(self):
        for output in ("المتجر لا يرد", "--api=http://127.0.0.1:1/", "--help", "-", "-3 degrees"):
            self.assertEqual(self.notify({**PROBLEM, "output": output}, *TEMPLATE)[0], 0)
            self.assertEqual(ArabyBot.got[-1][2]["variables"][1], output + "; 2026-12-23 09:10:00")

    def test_the_log(self):
        path = os.path.join(self.folder.name, "sent.log")
        self.notify(PROBLEM, *TEMPLATE, "--log", path)
        self.assertRegex(pathlib.Path(path).read_text(), r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d CRITICAL web1: Shop to 2010\.\.\.567: sent\n$")


if __name__ == "__main__":
    unittest.main()
