import os
from dotenv import load_dotenv

load_dotenv()


def _req(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


TWILIO_ACCOUNT_SID = _req("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = _req("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_FROM = _req("TWILIO_WHATSAPP_FROM")
MY_WHATSAPP_NUMBER = _req("MY_WHATSAPP_NUMBER")
TWILIO_REMINDER_CONTENT_SID = os.getenv("TWILIO_REMINDER_CONTENT_SID", "")
PUBLIC_WEBHOOK_URL = os.getenv("PUBLIC_WEBHOOK_URL", "")
VALIDATE_TWILIO_SIGNATURE = os.getenv("VALIDATE_TWILIO_SIGNATURE", "true").lower() == "true"

GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json")
GOOGLE_SHEET_ID = _req("GOOGLE_SHEET_ID")
GOOGLE_WORKSHEET_NAME = os.getenv("GOOGLE_WORKSHEET_NAME", "Expenses")

TIMEZONE = os.getenv("TIMEZONE", "UTC")
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR")
DAILY_PROMPT_TIME = os.getenv("DAILY_PROMPT_TIME", "21:00")

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
