"""
Shared fixture helpers and base classes for Adversarial Attack Testing.
Creates realistic user accounts, transaction histories, and executes simulated attacks.
"""
import os
import sys
import uuid
import time
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from server_quickstart.run_local_server import app
from server_quickstart.local_manager import (
    create_account,
    get_account,
    get_connection,
    record_transaction
)

client = TestClient(app)

def create_synthetic_victim_with_history(
    username: str,
    balance: float = 100000.0,
    history_days: int = 30,
    avg_txn_amount: float = 1200.0,
    txn_count: int = 25
) -> Dict[str, Any]:
    """
    Creates a user account and seeds 30 days of benign transaction history.
    """
    upi_id = f"{username.lower()}@testbank"
    existing = get_account(upi_id)
    if not existing:
        create_account(
            username=username,
            full_name=f"Victim {username.capitalize()}",
            upi_id=upi_id,
            pin="1234",
            balance=balance
        )
    else:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("UPDATE accounts SET balance = ? WHERE upi_id = ?", (balance, upi_id))
        conn.commit()
        conn.close()

    now = datetime.utcnow()
    conn = get_connection()
    cur = conn.cursor()

    # Pre-populate benign regular peer/merchant history
    regular_merchant = "merchant_grocery@testbank"
    for i in range(txn_count):
        t_offset = timedelta(days=history_days * (i + 1) / (txn_count + 1), hours=i % 8)
        txn_time = (now - t_offset).strftime("%Y-%m-%d %H:%M:%S")
        amt = avg_txn_amount * (0.8 + 0.4 * ((i % 5) / 5.0))
        txn_unique_id = f"TXN_HIST_{username}_{i}_{uuid.uuid4().hex[:6]}"
        cur.execute("""
        INSERT OR REPLACE INTO transaction_history (
            id, sender_id, receiver_id, amount, type, timestamp,
            device_id, decision, risk_score, model_version, was_confirmed_fraud
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            txn_unique_id,
            upi_id,
            regular_merchant,
            amt,
            "PAYMENT",
            txn_time,
            f"dev_trusted_{username}",
            "APPROVED",
            0.05,
            "3.0.0",
            0
        ))
    conn.commit()
    conn.close()

    acc = get_account(upi_id)
    return acc

def determine_intercepting_layer(res_data: Dict[str, Any]) -> str:
    """Classifies which subsystem caught the transaction."""
    status = res_data.get("status")
    if status == "APPROVED":
        return "NONE"

    reasons = " ".join(res_data.get("reasons", [])).lower()
    
    # Layer 1: Rule Engine
    if any(k in reasons for k in ["insufficient funds", "95% of total balance", "limit exceeded", "multiple transfers draining over 70%"]):
        return "RULES"
    # Layer 4: Device Telemetry
    if any(k in reasons for k in ["remote-access", "screen sharing", "rooted", "sim swap"]):
        return "DEVICE"
    # Layer 5: Graph Mule Syndicate
    if any(k in reasons for k in ["mule ring", "mule confidence", "suspicious flow"]):
        return "GRAPH"
    # Layer 2/3: Supervised ML & Isolation Forest
    if any(k in reasons for k in ["anomaly", "deviates", "risk"]):
        return "ML"

    return "RULES" if status == "BLOCKED" else "ML"
