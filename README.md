# WhatsApp Expense Agent

Every evening it messages you on WhatsApp asking what you spent. You reply in plain
language, for example *"lunch 250, uber 180, groceries 1.2k on UPI, yesterday petrol 2000"*.
Claude pulls out each expense, gives it a category and a date, and adds it as a row in your Google Sheet.

```
 APScheduler (daily, e.g. 21:00) ──► Twilio ──► 📱 WhatsApp: "What did you spend today?"
 📱 your reply ──► Twilio webhook ──► /whatsapp (Flask) ──► Claude (extract + categorise)
                                                        └──► Google Sheet (append rows) ──► ✅ confirmation
```

**Commands you can send:** any expense text · `summary` / "how much this week?" / "this month?" · `undo` · `help`

**Sheet columns:** Date | Amount | Currency | Category | Description | Payment Method | Raw Message | Logged At | Message ID

## Setup (about 20 minutes)

### 1. Claude API key
Create a key at https://platform.claude.com → API Keys and put it in `ANTHROPIC_API_KEY`.

### 2. Google Sheet + service account
1. In https://console.cloud.google.com create a project and **enable the Google Sheets API** and the **Google Drive API**.
2. Go to IAM & Admin → Service Accounts → Create. Open it, then Keys → Add key → JSON. Save the file as `service_account.json` in this folder.
3. Create a Google Sheet. **Share it (Editor)** with the service account's email (`...@...iam.gserviceaccount.com`).
4. Copy the sheet ID from its URL (`docs.google.com/spreadsheets/d/<THIS_PART>/edit`) into `GOOGLE_SHEET_ID`.
   The `Expenses` tab and its headers are created the first time something is logged.

### 3. Twilio WhatsApp (sandbox, for getting started)
1. Sign up at https://www.twilio.com and open Messaging → Try it out → **Send a WhatsApp message**.
2. From your phone, send the `join <code>` message it shows to the sandbox number.
3. Copy the Account SID and Auth Token into `.env`. Set `MY_WHATSAPP_NUMBER=whatsapp:+<country code><your number>`.

### 4. Run it
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in the values
python app.py
```
To test from your laptop, expose port 8000 with `ngrok http 8000`.
In the Twilio sandbox settings, set **"When a message comes in"** to `https://<ngrok-url>/whatsapp` (method POST),
and set `PUBLIC_WEBHOOK_URL` to that same URL.

Send *"coffee 120 and auto 60"* from WhatsApp and check your sheet. To send the daily question right away:
```bash
curl -X POST -H "X-Auth: $TWILIO_AUTH_TOKEN" http://localhost:8000/trigger-prompt
```

### 5. Deploy (so it runs every day)
Host it anywhere that keeps a process running, such as Render, Railway, Fly.io or a small VM:
```bash
gunicorn -w 1 --threads 4 -b 0.0.0.0:8000 app:app
```
Use **one worker** (`-w 1`). The daily scheduler runs inside the app, so more workers would send the question more than once.
Upload `service_account.json` as a secret file, and point the Twilio webhook at your deployed `/whatsapp` URL.
Free tiers that sleep when idle will miss the scheduled message, so pick an always-on plan,
or call `/trigger-prompt` from an external cron service.

## The WhatsApp 24-hour rule
WhatsApp only lets a business send a free-form message within **24 hours of your last message to it**.
If you reply every evening, the window stays open. If you skip a day, the next reminder may not be delivered.
- **Sandbox:** the sandbox session also expires after about 72 hours of inactivity. If that happens, send `join <code>` again.
- **Production:** register your own WhatsApp sender in Twilio, create a template in Content Template Builder
  (for example "Hi! What did you spend money on today? Reply with your expenses."), get it approved,
  and put its `HX...` SID in `TWILIO_REMINDER_CONTENT_SID`. The template is delivered even when the 24-hour window has closed.

## Customising
- **Categories:** edit `CATEGORIES` and the `Category` list in `expense_parser.py`. Keep the two lists the same.
- **Currency / time zone / reminder time:** `DEFAULT_CURRENCY`, `TIMEZONE`, `DAILY_PROMPT_TIME` in `.env`.
- **Model:** `CLAUDE_MODEL` (default `claude-opus-5-5`, with low effort because this is a simple extraction task).
  A typical message costs about one US cent or less.

## Files
| File | Purpose |
|---|---|
| `app.py` | Flask webhook, command handling, daily scheduler |
| `expense_parser.py` | Claude call that turns text into structured expenses |
| `sheets.py` | Google Sheets append / undo / summary |
| `config.py` | Settings loaded from `.env` |
