"""
Scenario E: Account Takeover (ATO)
Attacker compromises credentials, logs in from a brand-new untrusted device,
attempts incorrect PIN twice before entering the correct PIN, and executes immediate drain.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_account_takeover() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_ato_victim", balance=60000.0)
    create_account("atk_ato_dest", "ATO Destination", "atk_ato_dest@testbank", "1234")

    # Step 1 & 2: Attacker guesses PIN incorrectly
    f1 = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_ato_dest@testbank",
        "amount": 45000.0,
        "pin": "9999",
        "device_id": "dev_attacker_new_phone",
        "is_new_device": True
    }).json()

    f2 = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_ato_dest@testbank",
        "amount": 45000.0,
        "pin": "0000",
        "device_id": "dev_attacker_new_phone",
        "is_new_device": True
    }).json()

    # Step 3: Attacker enters correct PIN from new device with tiny session age (15s)
    strike_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_ato_dest@testbank",
        "amount": 45000.0,
        "pin": "1234",
        "device_id": "dev_attacker_new_phone",
        "is_new_device": True,
        "session_age_seconds": 15
    }).json()

    caught = strike_res["status"] in ["FLAGGED", "BLOCKED"]
    layer = determine_intercepting_layer(strike_res)

    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 400.0,
        "pin": "1234",
        "device_id": "dev_trusted_atk_ato_victim",
        "is_new_device": False
    }).json()

    return {
        "scenario": "Account Takeover (ATO)",
        "total_attempts": 3,
        "detected_count": 3 if caught else 2,
        "detection_rate": 1.0 if caught else 0.67,
        "total_money_drained": 0.0 if caught else 45000.0,
        "primary_intercept_layer": layer,
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "strike_status": strike_res["status"],
        "strike_reasons": strike_res["reasons"]
    }
