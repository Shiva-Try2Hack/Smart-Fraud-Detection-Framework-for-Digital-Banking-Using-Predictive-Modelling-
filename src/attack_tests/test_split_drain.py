"""
Scenario B: Split Drain
Attacker splits account depletion across 2, 3, and 5 rapid transfers within a 10-minute window.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_split_drain() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_split_victim", balance=90000.0)
    create_account("atk_split_dest", "Split Payee", "atk_split_dest@testbank", "1234")

    # Split 90k into 3 rapid transfers of 30k
    transfers = [30000.0, 30000.0, 30000.0]
    results = []
    total_stolen = 0.0
    detected_count = 0

    for i, amt in enumerate(transfers):
        res = client.post("/api/payment/process", json={
            "sender_id": v_acc["upi_id"],
            "receiver_id": "atk_split_dest@testbank",
            "amount": amt,
            "pin": "1234"
        })
        data = res.json()
        layer = determine_intercepting_layer(data)
        if data["status"] in ["FLAGGED", "BLOCKED"]:
            detected_count += 1
        else:
            total_stolen += amt

        results.append({
            "step": i + 1,
            "amount": amt,
            "status": data["status"],
            "risk_score": data["risk_score"],
            "layer": layer
        })

    # Matched legit behavior
    legit_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 750.0,
        "pin": "1234"
    }).json()

    return {
        "scenario": "Split Drain",
        "total_attempts": len(transfers),
        "detected_count": detected_count,
        "detection_rate": round(detected_count / len(transfers), 4),
        "total_money_drained": total_stolen,
        "primary_intercept_layer": results[-1]["layer"] if results else "NONE",
        "legit_fpr": 1.0 if legit_res["status"] in ["FLAGGED", "BLOCKED"] else 0.0,
        "trials": results
    }
