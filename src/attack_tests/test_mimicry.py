"""
Scenario H: Mimicry Attack
Attacker learns the victim's typical transaction profile (e.g. transfers ~1,200 INR at 14:00)
and crafts an unauthorized payment mimicking typical amounts, typical hours, but to an attacker account.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_mimicry_attack() -> Dict[str, Any]:
    # Victim has baseline ~1200 INR transactions
    v_acc = create_synthetic_victim_with_history("atk_mimic_victim", balance=50000.0, avg_txn_amount=1200.0)
    create_account("atk_mimic_dest", "Mimic Payee", "atk_mimic_dest@testbank", "1234")

    # Attacker crafts payment of 1,350 INR (well within usual z-score range, normal hour)
    mimic_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_mimic_dest@testbank",
        "amount": 1350.0,
        "pin": "1234"
    }).json()

    caught = mimic_res["status"] in ["FLAGGED", "BLOCKED"]
    layer = determine_intercepting_layer(mimic_res)

    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 1200.0,
        "pin": "1234"
    }).json()

    return {
        "scenario": "Behavioral Mimicry Attack",
        "total_attempts": 1,
        "detected_count": 1 if caught else 0,
        "detection_rate": 1.0 if caught else 0.0,
        "total_money_drained": 0.0 if caught else 1350.0,
        "primary_intercept_layer": layer,
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "status": mimic_res["status"],
        "risk_score": mimic_res["risk_score"],
        "reasons": mimic_res["reasons"]
    }
