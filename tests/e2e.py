"""Installs the script on a real monitoring system with the configuration of this repository, breaks a service and
reads what would reach WhatsApp. Run as root on a machine made for it: python3 tests/e2e.py nagios4|naemon|icinga2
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
got = []


class ArabyBot(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"success":true}')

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
        "define service {\n host_name web1\n service_description Shop\n check_command e2e-check!down\n %s}" % common, "")))
    run("chgrp", group, "/etc/arabybot.key")
    run("systemctl", "restart", name)


def icinga():
    folder = pathlib.Path("/etc/icinga2/conf.d")
    shutil.copy(str(HERE / "icinga2/whatsapp.conf"), str(folder / "whatsapp.conf"))
    replace(folder / "whatsapp.conf", '    "--template"', '    "--api" = "%s"\n    "--template"' % API)
    common = 'max_check_attempts = 1\n  check_interval = 5s\n  retry_interval = 5s\n  check_command = "e2e-check"\n'
    (folder / "e2e.conf").write_text("\n".join((
        'object CheckCommand "e2e-check" {\n  command = [ "/usr/local/bin/e2e-check", "$when$" ]\n}',
        'object User "sara" {\n  pager = "201001234567"\n  groups = [ "whatsapp" ]\n}',
        'object Host "web1" {\n  address = "127.0.0.1"\n  vars.when = "never"\n  %s}' % common,
        'object Host "db1" {\n  address = "127.0.0.1"\n  vars.when = "down"\n  %s}' % common,
        'object Service "Shop" {\n  host_name = "web1"\n  vars.when = "down"\n  %s}' % common, "")))
    run("chgrp", "nagios", "/etc/arabybot.key")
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
pathlib.Path("/etc/arabybot.key").write_text("abk_test\n")
pathlib.Path("/etc/arabybot.key").chmod(0o640)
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
BROKEN.unlink()
for body in wait_for(["OK web1: Shop", "UP db1"]):
    print(json.dumps(body))
    assert body["variables"][1].startswith("OK - fine"), body
assert len({body["reference"] for body in got}) == len(got), got
print("Everything arrived:", len(got), "messages")
