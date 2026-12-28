"""Installs both scripts on a real monitoring system with the configuration of this repository, breaks a service, a host
and the WhatsApp number, and reads what would reach WhatsApp. Run as root on a machine made for it: python3 tests/e2e.py nagios4|naemon|icinga2
"""
import http.server
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8099/v1"
BROKEN = pathlib.Path("/tmp/e2e-broken")
SAYS = "CRIT - it's \"down\"; `id` $(id) <b>50%</b> & 3|load=5"
TOKEN = "EAAB" + "x" * 40
got = []


class ArabyBot(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"success":true}')

    def do_GET(self):  # the same address also stands in for Meta's Graph API
        assert self.path.startswith("/v27.0/106540352242922?") and self.headers["Authorization"] == "Bearer " + TOKEN, self.path
        account = {"entity_type": "WABA", "id": "1", "can_send_message": "AVAILABLE"}
        if BROKEN.exists():
            account.update(can_send_message="BLOCKED", errors=[{"error_code": 141006, "error_description": "The payment method failed"}])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({
            "display_phone_number": "+20 100 123 4567", "verified_name": "Nile", "status": "CONNECTED", "quality_rating": "GREEN",
            "health_status": {"can_send_message": account["can_send_message"], "entities": [account]},
        }).encode())

    def log_message(self, *_):
        pass


def run(*command):
    print("$", *command, flush=True)
    subprocess.run(command, check=True)


def replace(path, old, new):
    text = pathlib.Path(path).read_text()
    assert old in text, (path, old)
    pathlib.Path(path).write_text(text.replace(old, new))


def nagios(name, group):
    folder = pathlib.Path("/etc", name)
    shutil.copy(str(HERE / "nagios/whatsapp.cfg"), str(folder / "conf.d/whatsapp.cfg"))
    replace(folder / "conf.d/whatsapp.cfg", "--template", "--api %s --template" % API)
    shutil.copy(str(HERE / "nagios/check_whatsapp.cfg"), str(folder / "conf.d/check_whatsapp.cfg"))
    main = next(path for path in (folder / "nagios.cfg", folder / "naemon.cfg") if path.exists())
    lines = [line for line in main.read_text().splitlines() if not line.startswith(("interval_length", "service_inter_check", "max_service_check_spread"))]
    main.write_text("\n".join([*lines, "interval_length=1", "service_inter_check_delay_method=n", ""]))
    common = "check_interval 5\n retry_interval 5\n max_check_attempts 1\n check_period e2e\n notification_period e2e\n notification_interval 0\n contacts sara\n"
    (folder / "conf.d/e2e.cfg").write_text("\n".join((
        "define timeperiod {\n timeperiod_name e2e\n alias Always\n %s\n}" % "\n ".join(
            day + " 00:00-24:00" for day in "sunday monday tuesday wednesday thursday friday saturday".split()),
        "define command {\n command_name e2e-check\n command_line /usr/local/bin/e2e-check $ARG1$\n}",
        "define contact {\n contact_name sara\n pager 201001234567\n service_notification_commands notify-service-by-whatsapp\n"
        " host_notification_commands notify-host-by-whatsapp\n service_notification_period e2e\n host_notification_period e2e\n"
        " service_notification_options w,c,r\n host_notification_options d,r\n}",
        "define host {\n host_name web1\n address 127.0.0.1\n check_command e2e-check!never\n %s}" % common,
        "define host {\n host_name db1\n address 127.0.0.1\n check_command e2e-check!down\n %s}" % common,
        "define service {\n host_name web1\n service_description Shop\n check_command e2e-check!down\n %s}" % common,
        "define service {\n host_name web1\n service_description WhatsApp number\n"
        " check_command check_whatsapp!106540352242922!--api http://127.0.0.1:8099\n %s}" % common, "")))
    run("chgrp", group, "/etc/arabybot.key", "/etc/whatsapp.token")
    run("systemctl", "restart", name)


def icinga():
    folder = pathlib.Path("/etc/icinga2/conf.d")
    shutil.copy(str(HERE / "icinga2/whatsapp.conf"), str(folder / "whatsapp.conf"))
    replace(folder / "whatsapp.conf", '    "--template"', '    "--api" = "%s"\n    "--template"' % API)
    shutil.copy(str(HERE / "icinga2/check_whatsapp.conf"), str(folder / "check_whatsapp.conf"))
    replace(folder / "check_whatsapp.conf", '  arguments = {', '  arguments = {\n    "--api" = "http://127.0.0.1:8099"')
    replace(folder / "check_whatsapp.conf", "  check_interval = 15m\n  retry_interval = 5m\n", "  max_check_attempts = 1\n  check_interval = 5s\n  retry_interval = 5s\n")
    common = 'max_check_attempts = 1\n  check_interval = 5s\n  retry_interval = 5s\n  check_command = "e2e-check"\n'
    (folder / "e2e.conf").write_text("\n".join((
        'object CheckCommand "e2e-check" {\n  command = [ "/usr/local/bin/e2e-check", "$when$" ]\n}',
        'object User "sara" {\n  pager = "201001234567"\n  groups = [ "whatsapp" ]\n}',
        'object Host "web1" {\n  address = "127.0.0.1"\n  vars.when = "never"\n  vars.whatsapp_phone_id = "106540352242922"\n  %s}' % common,
        'object Host "db1" {\n  address = "127.0.0.1"\n  vars.when = "down"\n  %s}' % common,
        'object Service "Shop" {\n  host_name = "web1"\n  vars.when = "down"\n  %s}' % common, "")))
    run("chgrp", "nagios", "/etc/arabybot.key", "/etc/whatsapp.token")
    run("icinga2", "daemon", "-C")
    run("systemctl", "restart", "icinga2")


def wait_for(heads):
    end = time.time() + 90
    while time.time() < end:
        found = {body["variables"][0]: body for body in got}
        if all(head in found for head in heads):
            return [found[head] for head in heads]
        time.sleep(1)
    raise SystemExit("Expected %s, got %s" % (heads, json.dumps(got, indent=1)))


system = sys.argv[1]
server = http.server.HTTPServer(("127.0.0.1", 8099), ArabyBot)
threading.Thread(target=server.serve_forever, daemon=True).start()
shutil.copy(str(HERE / "notify_whatsapp"), "/usr/local/bin/notify_whatsapp")
shutil.copy(str(HERE / "check_whatsapp"), "/usr/local/bin/check_whatsapp")
for path, secret in (("/etc/arabybot.key", "abk_test"), ("/etc/whatsapp.token", TOKEN)):
    pathlib.Path(path).write_text(secret + "\n")
    pathlib.Path(path).chmod(0o640)
pathlib.Path("/usr/local/bin/e2e-check").write_text(
    "#!/bin/sh\nif [ \"$1\" = down ] && [ -e %s ]; then cat <<'END'\n%s\nEND\nexit 2; fi\necho 'OK - fine'\n" % (BROKEN, SAYS))
pathlib.Path("/usr/local/bin/e2e-check").chmod(0o755)
BROKEN.touch()
if system == "icinga2":
    icinga()
else:
    nagios(system, "nagios" if system == "nagios4" else "naemon")

for body in wait_for(["CRITICAL web1: Shop", "DOWN db1"]):
    print(json.dumps(body))
    assert body["to"] == "201001234567" and body["template"] == "server_alert", body
    text = body["variables"][1]
    assert text.startswith("CRIT - it") and "down" in text and "uid=" not in text, text
number, = wait_for(["CRITICAL web1: WhatsApp number"])
print(json.dumps(number))
assert "WHATSAPP CRITICAL - +20 100 123 4567 (Nile): the WhatsApp account cannot send: The payment method failed" in number["variables"][1], number
BROKEN.unlink()
for body in wait_for(["OK web1: Shop", "UP db1"]):
    print(json.dumps(body))
    assert body["variables"][1].startswith("OK - fine"), body
number, = wait_for(["OK web1: WhatsApp number"])
print(json.dumps(number))
assert "connected, quality green" in number["variables"][1], number
assert len({body["reference"] for body in got}) == len(got), got
print("Everything arrived:", len(got), "messages")
