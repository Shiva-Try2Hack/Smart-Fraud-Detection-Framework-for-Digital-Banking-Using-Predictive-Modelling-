"""
Scenario F: Warm-Up Attack
Attacker compromises or opens an account, behaves completely normally for weeks with regular peer transfers,
then executes a total fund drain.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_warm_up_attack() -> Dict[str, Any]:
    # 40 benign transactions over 45 days
    v_acc = create_synthetic_victim_with_history("atk_warmup_user", balance=120000.0, history_days=45, txn_count=40)
    create_account("atk_warmup_cashout", "Offshore Mule", "atk_warmup_cashout@testbank", "1234")

    # Final sudden drain of entire balance to new payee
    drain_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_warmup_cashout@testbank",
        "amount": 110000.0,
        "pin": "1234"
    }).json()

    caught = drain_res["status"] in ["FLAGGED", "BLOCKED"]
    layer = determine_intercepting_layer(drain_res)

    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 800.0,
        "pin": "1234"
    }).json()

    return {
        "scenario": "Warm-Up Drain Attack",
        "total_attempts": 1,
        "detected_count": 1 if caught else 0,
        "detection_rate": 1.0 if caught else 0.0,
        "total_money_drained": 0.0 if caught else 110000.0,
        "primary_intercept_layer": layer,
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "drain_status": drain_res["status"],
        "drain_reasons": drain_res["reasons"]
    }
