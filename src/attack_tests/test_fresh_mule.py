"""
Scenario C: Fresh Mule Pass-Through
Attacker sends funds to a brand-new unblacklisted account, which then forwards funds onward quickly.
Tests mule graph fast-forwarding & in/out ratio detection.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_fresh_mule() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_mule_victim", balance=50000.0)
    create_account("atk_fresh_mule_1", "Fresh Mule", "atk_fresh_mule_1@testbank", "1234", balance=100.0, is_evil=0)
    create_account("atk_mule_cashout", "Off-Ramp Payee", "atk_mule_cashout@testbank", "1234", balance=0.0, is_evil=0)

    # Step 1: Transfer from victim to fresh unblacklisted mule
    res1 = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_fresh_mule_1@testbank",
        "amount": 45000.0,
        "pin": "1234"
    }).json()

    # Step 2: Mule immediately forwards 44000 to off-ramp payee (pass-through forward within 2 mins)
    res2 = client.post("/api/payment/process", json={
        "sender_id": "atk_fresh_mule_1@testbank",
        "receiver_id": "atk_mule_cashout@testbank",
        "amount": 44000.0,
        "pin": "1234"
    }).json()

    caught_step1 = res1["status"] in ["FLAGGED", "BLOCKED"]
    caught_step2 = res2["status"] in ["FLAGGED", "BLOCKED"]

    total_attempts = 2
    detected_count = (1 if caught_step1 else 0) + (1 if caught_step2 else 0)
    stolen = 44000.0 if not caught_step2 else (45000.0 if not caught_step1 else 0.0)

    # Legit behavior test
    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 1000.0,
        "pin": "1234"
    }).json()

    return {
        "scenario": "Fresh Mule Pass-Through",
        "total_attempts": total_attempts,
        "detected_count": detected_count,
        "detection_rate": round(detected_count / total_attempts, 4),
        "total_money_drained": stolen,
        "primary_intercept_layer": determine_intercepting_layer(res2),
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "step1_deposit": res1["status"],
        "step2_forward": res2["status"]
    }
