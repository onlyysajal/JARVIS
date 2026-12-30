"""Secure financial, shopping-cart prep, and receipt-tracking assistant (read/prep only).

Security invariants:
  • NEVER executes payments, purchases, or bank transfers autonomously.
  • NEVER stores banking passwords, OTPs, CVVs, PINs, or card numbers
    (enforced by `contains_sensitive_secret`).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs
from memory.sqlite_store import contains_sensitive_secret

_DB_PATH = RUNTIME_DIR / "finance_records.sqlite3"


def _init_db(db_path: Path = _DB_PATH) -> None:
    ensure_runtime_dirs()
    with closing(sqlite3.connect(str(db_path), timeout=10)) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS cart_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item TEXT NOT NULL,
                vendor TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL DEFAULT 0.0,
                currency TEXT NOT NULL DEFAULT 'INR',
                url TEXT NOT NULL DEFAULT '',
                added_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                vendor TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL DEFAULT 0.0,
                currency TEXT NOT NULL DEFAULT 'INR',
                status TEXT NOT NULL DEFAULT 'recorded',
                recorded_at TEXT NOT NULL
            );
            """
        )
        db.commit()


def finance_assistant(parameters: dict, **_kwargs) -> str:
    _init_db()
    params = parameters or {}
    action = str(params.get("action", "summary")).strip().lower()

    if action in ("pay", "checkout", "transfer", "purchase"):
        return (
            "Refused: autonomous payments/purchases are disabled by policy. "
            "Complete checkout directly through your payment provider's secure authentication screen."
        )

    for field in ("item", "title", "vendor", "url"):
        val = str(params.get(field, ""))
        if val and contains_sensitive_secret(val):
            return "Refused: sensitive payment credential or card/OTP/CVV detected."

    with closing(sqlite3.connect(str(_DB_PATH), timeout=10)) as db:
        db.row_factory = sqlite3.Row
        if action == "add_cart":
            item = str(params.get("item", "")).strip()
            if not item:
                return "Provide 'item' name."
            db.execute(
                "INSERT INTO cart_items(item, vendor, price, currency, url, added_at) VALUES (?,?,?,?,?,?)",
                (
                    item,
                    str(params.get("vendor", "")).strip(),
                    float(params.get("price", 0.0)),
                    str(params.get("currency", "INR")).strip().upper() or "INR",
                    str(params.get("url", "")).strip(),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            db.commit()
            return f"Added '{item}' to local shopping list (checkout requires manual payment)."

        if action == "compare":
            item = str(params.get("item", "")).strip().lower()
            rows = [dict(r) for r in db.execute("SELECT * FROM cart_items ORDER BY price ASC").fetchall()]
            if item:
                rows = [r for r in rows if item in r["item"].lower()]
            return json.dumps({"matches": rows, "cheapest": rows[0] if rows else None}, indent=2)

        if action == "record_receipt":
            title = str(params.get("title", "")).strip()
            if not title:
                return "Provide receipt 'title'."
            db.execute(
                "INSERT INTO receipts(title, vendor, amount, currency, status, recorded_at) VALUES (?,?,?,?,?,?)",
                (
                    title,
                    str(params.get("vendor", "")).strip(),
                    float(params.get("amount", 0.0)),
                    str(params.get("currency", "INR")).strip().upper() or "INR",
                    str(params.get("status", "recorded")).strip(),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            db.commit()
            return f"Recorded receipt '{title}'."

        if action == "summary":
            cart = [dict(r) for r in db.execute("SELECT * FROM cart_items ORDER BY id DESC LIMIT 20").fetchall()]
            recs = [dict(r) for r in db.execute("SELECT * FROM receipts ORDER BY id DESC LIMIT 20").fetchall()]
            return json.dumps({"cart_items": cart, "receipts": recs, "auto_payments_allowed": False}, indent=2)

    return "Use action: summary | add_cart | compare | record_receipt."


TOOL = {
    "name": "finance_assistant",
    "description": (
        "Local shopping-list, price comparison, and receipt tracker. "
        "NEVER stores CVVs/OTPs/PINs/passwords/card numbers and NEVER executes payments."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "summary | add_cart | compare | record_receipt"},
            "item": {"type": "STRING", "description": "Product name"},
            "title": {"type": "STRING", "description": "Receipt/invoice title"},
            "vendor": {"type": "STRING", "description": "Vendor/store name"},
            "price": {"type": "NUMBER", "description": "Item price"},
            "amount": {"type": "NUMBER", "description": "Receipt amount"},
            "currency": {"type": "STRING", "description": "Currency code (default INR)"},
            "url": {"type": "STRING", "description": "Product URL"},
            "status": {"type": "STRING", "description": "Receipt/order status"},
        },
        "required": ["action"],
    },
    "handler": finance_assistant,
}
