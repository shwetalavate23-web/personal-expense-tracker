"""Google Sheets storage for expenses."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

import gspread

import config
from expense_parser import Expense

HEADERS = [
    "Date", "Amount", "Currency", "Category", "Description",
    "Payment Method", "Raw Message", "Logged At", "Message ID",
]


def _worksheet() -> gspread.Worksheet:
    gc = gspread.service_account(filename=config.GOOGLE_SERVICE_ACCOUNT_FILE)
    sh = gc.open_by_key(config.GOOGLE_SHEET_ID)
    try:
        ws = sh.worksheet(config.GOOGLE_WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=config.GOOGLE_WORKSHEET_NAME, rows=1000, cols=len(HEADERS))
    if ws.row_values(1) != HEADERS:
        ws.update(range_name="A1", values=[HEADERS])
        ws.freeze(rows=1)
    return ws


def add_expenses(expenses: List[Expense], raw_message: str, message_id: str, now: datetime) -> None:
    rows = [
        [
            e.date, e.amount, e.currency, e.category, e.description,
            e.payment_method or "", raw_message, now.strftime("%Y-%m-%d %H:%M:%S"), message_id,
        ]
        for e in expenses
    ]
    _worksheet().append_rows(rows, value_input_option="USER_ENTERED")


def undo_last() -> List[List[str]]:
    """Delete every row from the most recent message. Returns the deleted rows."""
    ws = _worksheet()
    values = ws.get_all_values()
    if len(values) <= 1:
        return []
    last_id = values[-1][HEADERS.index("Message ID")]
    idx = [i for i, row in enumerate(values) if i > 0 and row[HEADERS.index("Message ID")] == last_id]
    deleted = [values[i] for i in idx]
    for i in reversed(idx):  # delete bottom-up so row numbers stay valid
        ws.delete_rows(i + 1)
    return deleted


def _to_date(value) -> date:
    # Sheets stores dates as serial numbers (days since 1899-12-30) when unformatted.
    if isinstance(value, (int, float)):
        return date(1899, 12, 30) + timedelta(days=int(value))
    return date.fromisoformat(str(value).strip())


def summary(period: str, today: date) -> Tuple[float, Dict[str, float], str]:
    if period == "today":
        start = today
    elif period == "week":
        start = today - timedelta(days=today.weekday())  # Monday
    else:
        start = today.replace(day=1)

    totals: Dict[str, float] = defaultdict(float)
    records = _worksheet().get_all_records(
        expected_headers=HEADERS, value_render_option="UNFORMATTED_VALUE"
    )
    for rec in records:
        try:
            d = _to_date(rec["Date"])
            amt = float(str(rec["Amount"]).replace(",", ""))
        except (TypeError, ValueError):
            continue
        if start <= d <= today:
            totals[rec["Category"]] += amt
    return sum(totals.values()), dict(totals), start.isoformat()
