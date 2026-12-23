# WhatsApp notifications for Nagios, Naemon and Icinga

[![Tests](https://github.com/arabybot/nagios-whatsapp/actions/workflows/tests.yml/badge.svg)](https://github.com/arabybot/nagios-whatsapp/actions/workflows/tests.yml)

`notify_whatsapp` sends the problems and recoveries of your monitoring to WhatsApp from your own business number. It goes through [ArabyBot](https://arabybot.com/integrations/nagios?lang=en) and Meta's official WhatsApp Business API, so there is no phone to keep connected.

- **Nagios Core 4, Naemon and Icinga 2**, with ready configuration for each. Every change is tested on the three, installed and running.
- **One Python file** and nothing to install beside it. Python 3.6 or newer.
- **No alert twice.** A send that fails for a moment is tried again, and ArabyBot recognises the same notification.
- **The key stays in a file** that only the monitoring user reads. It is never on a command line or in a log.

What arrives:

> Server alert: CRITICAL web1: Shop
> Details: CRIT - the shop does not answer; 2026-12-23 09:10:00

## Set it up

**1. In ArabyBot.** Connect your WhatsApp number, then create a send key under *Developer tools*. It starts with `abk_`. ArabyBot is a paid service; Meta charges template messages by the recipient's country.

**2. The template.** WhatsApp delivers a business message at any hour only when it uses a template Meta approved. Create one named `server_alert` in the *utility* category, with two variables:

> Server alert: {{1}}
> Details: {{2}}
> Sent by your monitoring system.

**3. The script and the key.** On the monitoring server, as root:

```
install -m 755 notify_whatsapp /usr/local/bin/
install -m 640 -g nagios /dev/null /etc/arabybot.key
```

Then write the key into `/etc/arabybot.key` with an editor. The group is the one your monitoring runs as: `nagios`, `naemon` or `icinga`.

**4. Try it** as that user, with your own phone:

```
sudo -u nagios notify_whatsapp --key-file /etc/arabybot.key --to 201001234567 \
  --template server_alert --host web1 --service Shop --state CRITICAL --output "This is a test"
```

**5. The configuration.**

| System | File | Then |
|---|---|---|
| Nagios Core, Naemon | [`nagios/whatsapp.cfg`](nagios/whatsapp.cfg) into your object configuration | Give the contact a `pager` and the two notification commands |
| Icinga 2 | [`icinga2/whatsapp.conf`](icinga2/whatsapp.conf) into `/etc/icinga2/conf.d/` | Give the user a `pager` and add them to the group `whatsapp` |

Write phones with the country code, such as `201001234567`. Several phones go in one field with commas between them. Reload, and send a custom notification to see it arrive.

## Options

| Option | What it is |
|---|---|
| `--key-file` | The file that holds the send key. The script refuses a file every user can read. |
| `--to` | The phone, or several with commas between them. |
| `--template`, `--language` | The approved template and its language, such as `en` or `ar`. Without a template a plain text goes out, which WhatsApp delivers only within 24 hours of that person's last message to your number. |
| `--from` | The number to send from, when your account has more than one. |
| `--log` | A file that gets one line for each message, without the key and without the alert's text. |
| `--type`, `--host`, `--service`, `--state`, `--output`, `--time`, `--author`, `--comment`, `--id` | What happened. The configuration files fill them in. |

## When a message does not arrive

Run step 4: the script says what went wrong. For real notifications add `--log /var/log/nagios/whatsapp.log` to the command.

| Reason | What to do |
|---|---|
| `INVALID_KEY` | The key is wrong or was revoked. |
| `no phone` | Fill in the contact's `pager`. |
| `no answer from ArabyBot` | The server must be able to open `https://app.arabybot.com`. A proxy is read from `https_proxy`. |
| Another code | It is described in the [send API guide](https://arabybot.com/guides/whatsapp-send-api-reference?lang=en). |

The script tries three times within 20 seconds, because Nagios stops a notification command after 30. Nagios does not try a failed notification again, so keep email beside WhatsApp for what must never be missed.

It sends text only, and a problem cannot be acknowledged from WhatsApp.

## Tests

`python3 tests/test_script.py` runs the script against a stand-in for the API. `tests/e2e.py` installs it with this repository's configuration on a real system, breaks a service and a host, and reads what is sent.

Also from ArabyBot: alerts on WhatsApp from [Checkmk](https://github.com/arabybot/checkmk-whatsapp), [Zabbix](https://github.com/arabybot/zabbix-whatsapp), and [Prometheus Alertmanager and Grafana](https://github.com/arabybot/arabybot-go#alerts-on-whatsapp).

<div dir="rtl">

## بالعربي

`notify_whatsapp` ملف واحد يرسل تنبيهات Nagios وNaemon وIcinga إلى واتساب من رقم شركتك، عبر عربي بوت والواجهة الرسمية من ميتا. ضع مفتاح الإرسال في ملف لا يقرؤه إلا مستخدم المراقبة، واكتب رقم كل زميل في خانة `pager`، ثم انسخ ملف الإعداد الجاهز لنظامك. [الشرح كامل بالعربية](https://arabybot.com/integrations/nagios).

</div>

MIT licence. Nagios, Naemon and Icinga are trademarks of their owners; this project is not affiliated with them.
