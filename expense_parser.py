"""Turns a free-text WhatsApp message into structured expenses using Claude."""
from __future__ import annotations

from datetime import date
from typing import List, Literal, Optional

import anthropic
from pydantic import BaseModel, Field

import config

CATEGORIES = [
    "Food & Dining",
    "Groceries",
    "Transport",
    "Fuel",
    "Shopping",
    "Bills & Utilities",
    "Rent",
    "Health",
    "Entertainment",
    "Travel",
    "Education",
    "Personal Care",
    "Gifts & Donations",
    "Subscriptions",
    "Other",
]

Category = Literal[
    "Food & Dining", "Groceries", "Transport", "Fuel", "Shopping",
    "Bills & Utilities", "Rent", "Health", "Entertainment", "Travel",
    "Education", "Personal Care", "Gifts & Donations", "Subscriptions", "Other",
]


class Expense(BaseModel):
    date: str = Field(description="ISO date YYYY-MM-DD the money was spent")
    amount: float = Field(description="Amount spent, positive number")
    currency: str = Field(description="ISO currency code, e.g. INR, USD")
    category: Category
    description: str = Field(description="Short description, e.g. 'Lunch at office canteen'")
    payment_method: Optional[str] = Field(
        default=None, description="UPI, cash, card, etc. if mentioned, else null"
    )


class ParsedMessage(BaseModel):
    intent: Literal["log_expenses", "no_expenses", "summary", "undo", "other"]
    expenses: List[Expense] = Field(default_factory=list)
    summary_period: Optional[Literal["today", "week", "month"]] = None
    clarification: Optional[str] = Field(
        default=None,
        description="A short question to ask the user if an amount is missing or ambiguous",
    )


# Kept byte-for-byte stable so it can be prompt-cached; today's date goes in the user turn.
SYSTEM_PROMPT = f"""You are a personal expense-tracking assistant that reads WhatsApp messages.

Classify the message's intent:
- log_expenses: the user describes money they spent (one or many items).
- no_expenses: the user says they spent nothing ("nothing today", "no expenses").
- summary: the user asks how much they spent (set summary_period to today, week or month).
- undo: the user wants to remove the last thing they logged ("undo", "delete that").
- other: anything else (greetings, unrelated chat).

For log_expenses, extract every separate expense:
- Pick exactly one category from: {", ".join(CATEGORIES)}.
  Groceries = supermarket/vegetables/household staples; Food & Dining = restaurants, cafes,
  takeaway, Swiggy/Zomato; Transport = cab, auto, metro, bus, Uber/Ola, parking;
  Subscriptions = Netflix, Spotify, gym memberships, app plans.
- Resolve relative dates ("yesterday", "on Monday") against the date given with the message.
  Default to that date when none is mentioned.
- Amounts: understand "2k" = 2000, "1.5L" = 150000, "Rs", "₹", "$", "bucks".
  If no currency is given, use the default currency provided with the message.
- If one item's amount is missing, skip that item and put a short question in clarification.
- Never invent expenses that the user did not mention.
"""


_client = anthropic.Anthropic()


def parse_message(text: str, today: date) -> ParsedMessage:
    response = _client.beta.messages.parse(
        model=config.CLAUDE_MODEL,
        max_tokens=4000,
        output_config={"effort": "low"},  # simple extraction: low effort keeps it fast and cheap
        # Retry automatically on another model if a request is ever declined.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        messages=[{
            "role": "user",
            "content": (
                f"Today's date: {today.isoformat()} ({today.strftime('%A')})\n"
                f"Default currency: {config.DEFAULT_CURRENCY}\n\n"
                f"Message:\n{text}"
            ),
        }],
        output_format=ParsedMessage,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        return ParsedMessage(intent="other")
    return response.parsed_output
