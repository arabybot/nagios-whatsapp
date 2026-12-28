# WhatsApp for Nagios, Naemon and Icinga: notifications, and a check of the number itself

[![Tests](https://github.com/arabybot/nagios-whatsapp/actions/workflows/tests.yml/badge.svg)](https://github.com/arabybot/nagios-whatsapp/actions/workflows/tests.yml)

Two plugins, one Python file each:

| | What it does | What it needs |
|---|---|---|
| [`notify_whatsapp`](#set-it-up) | Sends the problems and recoveries of your monitoring to WhatsApp | An [ArabyBot](https://arabybot.com/integrations/nagios?lang=en) account |
| [`check_whatsapp`](#check_whatsapp-is-the-number-itself-healthy) | Watches a WhatsApp Business number: can it send, its quality, its limit and its templates | Only a token of your own Meta app, whoever your provider is |

## Notifications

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

## check_whatsapp: is the number itself healthy?

A business usually learns from its customers that WhatsApp stopped. Meta had said so hours earlier: the payment method failed, the quality turned red, or the template that carries every order was paused. `check_whatsapp` asks Meta's own API and tells your monitoring.

```
$ check_whatsapp --phone-id 106540352242922 --token-file /etc/whatsapp.token --account-id 102290129340398
WHATSAPP OK - +20 100 123 4567 (Nile Store): connected, quality green, up to 2,000 customers a day, 14 approved templates | quality=3;;;1;3 daily_limit=2000 templates_approved=14 templates_stopped=0 templates_rejected=1 time=0.412s
```

It only reads. It sends no message, costs nothing, and does not need ArabyBot.

| State | When |
|---|---|
| CRITICAL | Meta says the number, the WhatsApp account, the business portfolio or the app cannot send, with Meta's own reason and advice; the number is disconnected or restricted; the quality is red; a template you named is paused, disabled, rejected or gone |
| WARNING | Something sends with a limit; the number is flagged or pending; the quality is yellow; a template you named waits for review, changed its category or has a red quality; without `--template`, any paused or disabled template |
| UNKNOWN | Meta did not answer, refused the token, or an option is wrong |

**The token.** In Meta's *Business settings* > *System users*, make a system user, give it your app and your WhatsApp account, and generate a token with the permission `whatsapp_business_management` and no other. Then, on the monitoring server:

```
install -m 755 check_whatsapp /usr/local/bin/
install -m 640 -g nagios /dev/null /etc/whatsapp.token
```

and write the token into the file with an editor. The two IDs are in your app under *WhatsApp* > *API setup*.

| System | File |
|---|---|
| Nagios Core, Naemon | [`nagios/check_whatsapp.cfg`](nagios/check_whatsapp.cfg) |
| Icinga 2 | [`icinga2/check_whatsapp.conf`](icinga2/check_whatsapp.conf) |

| Option | What it is |
|---|---|
| `--phone-id` | The phone number ID, not the phone itself. |
| `--token-file` | The file that holds the token. The check refuses a file every user can read. |
| `--account-id` | The WhatsApp Business account ID. With it the templates are watched too. |
| `--template` | A template you cannot do without: `order_ready`, `order_ready/ar`, or `order_ready/ar=UTILITY` to hear when Meta moves it to another category, which changes its price. Several times for several templates. |
| `--ignore-yellow` | A yellow quality is not a warning. |
| `--minimum-limit` | Warn when the number may write to fewer new customers a day than this. |
| `--timeout`, `--api-version` | Seconds for each question to Meta, and the version of its Graph API. |

Every 15 minutes is enough: Meta's quality and limits do not move faster.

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

`python3 tests/test_script.py` and `python3 tests/test_check.py` run the two plugins against stand-ins for ArabyBot's API and Meta's. `tests/e2e.py` installs both with this repository's configuration on a real system, breaks a service, a host and the WhatsApp account, and reads what is sent.

Also from ArabyBot: alerts on WhatsApp from [Checkmk](https://github.com/arabybot/checkmk-whatsapp), [Zabbix](https://github.com/arabybot/zabbix-whatsapp), and [Prometheus Alertmanager and Grafana](https://github.com/arabybot/arabybot-go#alerts-on-whatsapp).

<div dir="rtl">

## بالعربي

`notify_whatsapp` ملف واحد يرسل تنبيهات Nagios وNaemon وIcinga إلى واتساب من رقم شركتك، عبر عربي بوت والواجهة الرسمية من ميتا. ضع مفتاح الإرسال في ملف لا يقرؤه إلا مستخدم المراقبة، واكتب رقم كل زميل في خانة `pager`، ثم انسخ ملف الإعداد الجاهز لنظامك. [الشرح كامل بالعربية](https://arabybot.com/integrations/nagios).

و`check_whatsapp` يراقب رقم الواتساب نفسه عند ميتا: هل يستطيع الإرسال، وما جودته، وما حدّه اليومي، وهل أوقفت ميتا قالبًا تعتمد عليه. يقرأ فقط ولا يرسل شيئًا، ولا يحتاج حسابًا في عربي بوت.

</div>

MIT licence. Nagios, Naemon, Icinga and WhatsApp are trademarks of their owners; this project is not affiliated with them.
