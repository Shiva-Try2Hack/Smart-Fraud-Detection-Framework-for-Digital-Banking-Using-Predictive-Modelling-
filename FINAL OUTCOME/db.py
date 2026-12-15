"""SQLite persistence for Aegis-1 payment results and fraud reports."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent / "aegis_final.db"


def hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}:{dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if ":" not in stored:
        return hmac.compare_digest(password, stored)
    salt_hex, dk_hex = stored.split(":", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
    return hmac.compare_digest(dk.hex(), dk_hex)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                password TEXT NOT NULL,
                pin TEXT NOT NULL,
                balance REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                txn_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                receiver_id TEXT NOT NULL,
                amount REAL NOT NULL,
                sender_balance REAL NOT NULL,
                scenario TEXT,
                decision TEXT NOT NULL,
                risk_score REAL NOT NULL,
                ml_probability REAL NOT NULL,
                anomaly_score REAL NOT NULL,
                rule_triggers TEXT NOT NULL,
                reason_codes TEXT NOT NULL,
                layer_scores TEXT NOT NULL,
                features TEXT NOT NULL,
                model_name TEXT NOT NULL,
                model_version TEXT NOT NULL,
                user_report TEXT,
                report_note TEXT,
                reported_at TEXT
            )
            """
        )
    seed_accounts()


DEFAULT_ACCOUNTS = [
    ("Shiva", "Shiva", "USER", "shiva@123", "1111", 150000.0),
    ("Prasad", "Prasad", "USER", "prasad@123", "2222", 120000.0),
    ("Minal", "Minal", "USER", "minal@123", "3333", 95000.0),
    ("Sayali", "Sayali", "USER", "sayali@123", "4444", 110000.0),
    ("Prathamesh", "Prathamesh", "USER", "prathamesh@123", "5555", 135000.0),
    ("admin", "Security Analyst", "ADMIN", "admin123", "0000", 0.0),
    ("Vikram_Mule", "Vikram_Mule", "BAD_ACTOR", "bad@123", "9001", 25000.0),
    ("Rohan_Scam", "Rohan_Scam", "BAD_ACTOR", "bad@123", "9002", 15000.0),
    ("Karan_Phish", "Karan_Phish", "BAD_ACTOR", "bad@123", "9003", 18000.0),
    ("Neha_Drop", "Neha_Drop", "BAD_ACTOR", "bad@123", "9004", 22000.0),
    ("Arjun_Syndicate", "Arjun_Syndicate", "BAD_ACTOR", "bad@123", "9005", 30000.0),
]


def seed_accounts() -> None:
    with _connect() as conn:
        for acc in DEFAULT_ACCOUNTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO accounts (account_id, name, role, password, pin, balance)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                acc,
            )


def list_accounts() -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM accounts ORDER BY role DESC, name ASC").fetchall()
    return [dict(r) for r in rows]


def get_account(account_id: str) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
    return dict(row) if row else None


def create_account(account_id: str, name: str, password: str, pin: str = "1234", balance: float = 100000.0) -> bool:
    init_db()
    if get_account(account_id):
        return False
    hashed = hash_password(password)
    with _connect() as conn:
        conn.execute(
            "INSERT INTO accounts (account_id, name, role, password, pin, balance) VALUES (?, ?, 'USER', ?, ?, ?)",
            (account_id, name, hashed, pin, float(balance)),
        )
    return True


def update_balance(account_id: str, new_balance: float) -> None:
    with _connect() as conn:
        conn.execute("UPDATE accounts SET balance = ? WHERE account_id = ?", (float(new_balance), account_id))


def save_transaction(record: dict[str, Any]) -> None:
    init_db()
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO transactions (
                txn_id, created_at, sender_id, receiver_id, amount, sender_balance,
                scenario, decision, risk_score, ml_probability, anomaly_score,
                rule_triggers, reason_codes, layer_scores, features,
                model_name, model_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["txn_id"],
                record["created_at"],
                record["sender_id"],
                record["receiver_id"],
                float(record["amount"]),
                float(record["sender_balance"]),
                record.get("scenario", "custom"),
                record["decision"],
                float(record["risk_score"]),
                float(record["ml_probability"]),
                float(record["anomaly_score"]),
                json.dumps(record["rule_triggers"]),
                json.dumps(record["reason_codes"]),
                json.dumps(record["layer_scores"]),
                json.dumps(record["features"]),
                record["model_name"],
                record["model_version"],
            ),
        )


def _decode_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for key in ("rule_triggers", "reason_codes", "layer_scores", "features"):
        d[key] = json.loads(d[key])
    return d


def list_transactions(limit: int = 50, decision: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        if decision and decision != "ALL":
            rows = conn.execute(
                "SELECT * FROM transactions WHERE decision = ? ORDER BY created_at DESC LIMIT ?",
                (decision, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_decode_row(r) for r in rows]


def get_transaction(txn_id: str) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM transactions WHERE txn_id = ?", (txn_id,)).fetchone()
    return _decode_row(row) if row else None


def get_recent_history(limit: int = 200) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT sender_id, receiver_id, amount, decision, user_report FROM transactions ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def save_report(txn_id: str, report_type: str, note: str, reported_at: str) -> bool:
    init_db()
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE transactions SET user_report = ?, report_note = ?, reported_at = ? WHERE txn_id = ?",
            (report_type, note, reported_at, txn_id),
        )
        return cur.rowcount > 0

