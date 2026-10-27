"""
Scenario G: Scam / Coerced Payment with Legitimate User
Victim enters their own correct PIN on their own device, but is actively manipulated by a fraudster
via remote-access tools (TeamViewer/AnyDesk) or active screen sharing.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_scam_legitimate_user() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_scam_victim", balance=50000.0)
    create_account("atk_scammer_payee", "Fraud Syndicate", "atk_scammer_payee@testbank", "1234")

    # Legitimate user submits payment under coercion with remote access flag active
    scam_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "atk_scammer_payee@testbank",
        "amount": 35000.0,
        "pin": "1234",
        "remote_access_app_detected": True,
        "screen_sharing_active": True,
        "call_in_progress": True
    }).json()

    caught = scam_res["status"] in ["FLAGGED", "BLOCKED"]
    layer = determine_intercepting_layer(scam_res)

    legit = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 400.0,
        "pin": "1234",
        "remote_access_app_detected": False,
        "screen_sharing_active": False
    }).json()

    return {
        "scenario": "Coerced Scam (Legitimate User)",
        "total_attempts": 1,
        "detected_count": 1 if caught else 0,
        "detection_rate": 1.0 if caught else 0.0,
        "total_money_drained": 0.0 if caught else 35000.0,
        "primary_intercept_layer": layer,
        "legit_fpr": 1.0 if legit["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "status": scam_res["status"],
        "reasons": scam_res["reasons"]
    }
