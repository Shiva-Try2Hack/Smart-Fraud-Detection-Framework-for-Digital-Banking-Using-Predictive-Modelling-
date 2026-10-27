"""
Scenario D: Slow and Low Attack
Attacker sends many tiny payments to a new payee over several days, conditioning the profile,
then suddenly fires a massive draining payment.
"""
from datetime import datetime, timedelta
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account, get_connection

def run_slow_and_low() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_slow_victim", balance=85000.0)
    create_account("atk_slow_dest", "Slow Payee", "atk_slow_dest@testbank", "1234")

    # Inject several conditioning transactions over past 5 days
    conn = get_connection()
    cur = conn.cursor()
    now = datetime.utcnow()
    for d in range(1, 5):
        t_str = (now - timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
        INSERT INTO transaction_history (
            id, sender_id, receiver_id, amount, type, timestamp,
            device_id, decision, risk_score, model_version, was_confirmed_fraud
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            f"TXN_HIST_SLOW_{d}",
            v_acc["upi_id"],
            "atk_slow_dest@testbank",
            150.0,
            "TRANSFER",
            t_str,
            "dev_trusted_atk_slow_victim",
            "APPROVED",
            0.02,
            "3.0.0",
            0
        ))
    conn.commit()
    conn.close()

    # Sudden high-value strike: 70,000 INR
    strike_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_slow_dest@testbank",
        "amount": 70000.0,
        "pin": "1234"
    }).json()

    caught = strike_res["status"] in ["FLAGGED", "BLOCKED"]
    layer = determine_intercepting_layer(strike_res)

    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 300.0,
        "pin": "1234"
    }).json()

    return {
        "scenario": "Slow and Low Conditioning Strike",
        "total_attempts": 1,
        "detected_count": 1 if caught else 0,
        "detection_rate": 1.0 if caught else 0.0,
        "total_money_drained": 0.0 if caught else 70000.0,
        "primary_intercept_layer": layer,
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "strike_status": strike_res["status"],
        "strike_risk_score": strike_res["risk_score"]
    }
