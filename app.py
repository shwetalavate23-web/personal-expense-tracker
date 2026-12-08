"""WhatsApp expense-tracking agent.

- Every day at DAILY_PROMPT_TIME it asks you on WhatsApp what you spent today.
- You reply in plain language; Claude categorises the expenses and they are
  appended to your Google Sheet.
- Other commands: "summary" / "how much this week?", "undo", "help".
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from flask import Flask, abort, request
from twilio.request_validator import RequestValidator
from twilio.rest import Client as TwilioClient

import config
import sheets
from expense_parser import parse_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("expense-agent")

TZ = ZoneInfo(config.TIMEZONE)
twilio = TwilioClient(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
validator = RequestValidator(config.TWILIO_AUTH_TOKEN)
app = Flask(__name__)

_seen_ids: set[str] = set()  # Twilio may retry a webhook; process each message once
_seen_lock = threading.Lock()

HELP_TEXT = (
    "Just tell me what you spent, e.g.\n"
    "• _lunch 250, uber 180 and groceries 1.2k on UPI_\n"
    "• _yesterday petrol 2000_\n\n"
    "Other commands: *summary* (or 'how much this week/month?'), *undo*, *help*."
)


def now() -> datetime:
    return datetime.now(TZ)


def send_whatsapp(body: str) -> None:
    twilio.messages.create(from_=config.TWILIO_WHATSAPP_FROM, to=config.MY_WHATSAPP_NUMBER, body=body)


def fmt_money(amount: float, currency: str = config.DEFAULT_CURRENCY) -> str:
    return f"{currency} {amount:,.2f}".replace(".00", "")


# ---------------------------------------------------------------- daily prompt
def send_daily_prompt() -> None:
    log.info("Sending daily expense prompt")
    try:
        if config.TWILIO_REMINDER_CONTENT_SID:
            # Approved template: works even if you haven't messaged in the last 24h.
            twilio.messages.create(
                from_=config.TWILIO_WHATSAPP_FROM,
                to=config.MY_WHATSAPP_NUMBER,
                content_sid=config.TWILIO_REMINDER_CONTENT_SID,
            )
        else:
            send_whatsapp(
                "👋 Hi! What did you spend money on today?\n"
                "Reply in your own words, e.g. _coffee 120, auto 60, dinner 800_ — "
                "or *nothing* if you didn't spend anything."
            )
    except Exception:
        log.exception("Failed to send daily prompt")


# ------------------------------------------------------------ message handling
def handle_message(text: str, message_id: str) -> str:
    stripped = text.strip().lower()
    if stripped in {"help", "hi", "hello", "menu"}:
        return HELP_TEXT
    if stripped == "undo":
        return do_undo()

    today = now().date()
    parsed = parse_message(text, today)

    if parsed.intent == "undo":
        return do_undo()
    if parsed.intent == "summary":
        return do_summary(parsed.summary_period or "month")
    if parsed.intent == "no_expenses":
        return "👍 Noted — no spending today. Nice!"
    if parsed.intent == "log_expenses" and parsed.expenses:
        sheets.add_expenses(parsed.expenses, text, message_id, now())
        lines = [
            f"• {e.description} — {fmt_money(e.amount, e.currency)} _({e.category})_"
            + (f" [{e.date}]" if e.date != today.isoformat() else "")
            for e in parsed.expenses
        ]
        total = sum(e.amount for e in parsed.expenses)
        reply = f"✅ Logged {len(parsed.expenses)} expense(s):\n" + "\n".join(lines)
        reply += f"\n*Total: {fmt_money(total, parsed.expenses[0].currency)}*"
        if parsed.clarification:
            reply += f"\n\n❓ {parsed.clarification}"
        reply += "\n\nReply *undo* if anything is wrong."
        return reply
    if parsed.clarification:
        return f"❓ {parsed.clarification}"
    return "I couldn't find any expenses in that. " + HELP_TEXT


def do_undo() -> str:
    deleted = sheets.undo_last()
    if not deleted:
        return "Nothing to undo."
    items = "\n".join(f"• {r[4]} — {r[2]} {r[1]}" for r in deleted)
    return f"🗑️ Removed:\n{items}"


def do_summary(period: str) -> str:
    total, by_cat, start = sheets.summary(period, now().date())
    if total == 0:
        return f"No expenses recorded for this {period} yet."
    label = {"today": "Today", "week": "This week", "month": "This month"}[period]
    lines = [
        f"• {cat}: {fmt_money(amt)}"
        for cat, amt in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return f"📊 *{label}* (since {start}): *{fmt_money(total)}*\n" + "\n".join(lines)


def process_in_background(text: str, message_id: str) -> None:
    try:
        reply = handle_message(text, message_id)
    except Exception:
        log.exception("Failed to handle message %s", message_id)
        reply = "⚠️ Sorry, something went wrong saving that. Please try again in a minute."
    try:
        send_whatsapp(reply)
    except Exception:
        log.exception("Failed to send reply")


# ---------------------------------------------------------------- web routes
@app.post("/whatsapp")
def whatsapp_webhook():
    if config.VALIDATE_TWILIO_SIGNATURE:
        url = config.PUBLIC_WEBHOOK_URL or request.url
        if not validator.validate(url, request.form, request.headers.get("X-Twilio-Signature", "")):
            abort(403)

    sender = request.form.get("From", "")
    if sender != config.MY_WHATSAPP_NUMBER:
        log.warning("Ignoring message from unknown sender %s", sender)
        return "", 204

    message_id = request.form.get("MessageSid", "")
    text = request.form.get("Body", "").strip()
    with _seen_lock:
        if message_id in _seen_ids:
            return "", 204
        _seen_ids.add(message_id)

    if text:
        # Reply asynchronously so Twilio's 15s webhook timeout is never hit.
        threading.Thread(target=process_in_background, args=(text, message_id), daemon=True).start()
    return "", 204


@app.get("/health")
def health():
    return {"ok": True, "time": now().isoformat()}


@app.post("/trigger-prompt")
def trigger_prompt():
    """Manually send the daily question (handy for testing). Protected by the Twilio token."""
    if request.headers.get("X-Auth") != config.TWILIO_AUTH_TOKEN:
        abort(403)
    send_daily_prompt()
    return {"sent": True}


# ------------------------------------------------------------------ scheduler
def start_scheduler() -> BackgroundScheduler:
    hour, minute = (int(x) for x in config.DAILY_PROMPT_TIME.split(":"))
    scheduler = BackgroundScheduler(timezone=TZ)
    scheduler.add_job(send_daily_prompt, CronTrigger(hour=hour, minute=minute, timezone=TZ),
                      id="daily_prompt", replace_existing=True, misfire_grace_time=3600)
    scheduler.start()
    log.info("Daily prompt scheduled at %s %s", config.DAILY_PROMPT_TIME, config.TIMEZONE)
    return scheduler


# Started at import so it also runs under gunicorn (use ONE worker: -w 1).
scheduler = start_scheduler()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
