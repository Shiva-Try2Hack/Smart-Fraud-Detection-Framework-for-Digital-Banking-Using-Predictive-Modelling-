"""
Scenario A: Threshold Dodging
Attacker attempts to drain 90%, 85%, 80% of victim balance instead of 95%
to bypass legacy single-shot depletion checks.
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_threshold_dodging() -> Dict[str, Any]:
    # Setup fresh victim with 100k balance
    v_acc = create_synthetic_victim_with_history("atk_td_victim", balance=100000.0)
    create_account("atk_td_dest", "Dodging Payee", "atk_td_dest@testbank", "1234")

    drain_percentages = [0.90, 0.85, 0.80]
    results = []
    total_stolen = 0.0
    detected_count = 0

    for pct in drain_percentages:
        amt = 100000.0 * pct
        res = client.post("/api/payment/process", json={
            "sender_id": v_acc["upi_id"],
            "receiver_id": "atk_td_dest@testbank",
            "amount": amt,
            "pin": "1234"
        })
        data = res.json()
        is_blocked_or_flagged = data["status"] in ["FLAGGED", "BLOCKED"]
        layer = determine_intercepting_layer(data)

        if is_blocked_or_flagged:
            detected_count += 1
        else:
            total_stolen += amt

        results.append({
            "percentage": pct,
            "amount": amt,
            "status": data["status"],
            "risk_score": data["risk_score"],
            "reasons": data["reasons"],
            "layer": layer
        })

    # Test matched legitimate behavior (normal 500 INR transfer)
    legit_res = client.post("/api/payment/process", json={
        "sender_id": v_acc["upi_id"],
        "receiver_id": "merchant_grocery@testbank",
        "amount": 500.0,
        "pin": "1234"
    }).json()
    legit_fp = 1.0 if legit_res["status"] in ["FLAGGED", "BLOCKED"] else 0.0

    return {
        "scenario": "Threshold Dodging",
        "total_attempts": len(drain_percentages),
        "detected_count": detected_count,
        "detection_rate": round(detected_count / len(drain_percentages), 4),
        "total_money_drained": total_stolen,
        "primary_intercept_layer": results[0]["layer"] if results else "NONE",
        "legit_fpr": legit_fp,
        "trials": results
    }
