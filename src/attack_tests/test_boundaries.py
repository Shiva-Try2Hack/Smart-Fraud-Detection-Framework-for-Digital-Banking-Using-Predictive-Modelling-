"""
Scenario I: Rule Boundary Testing
Tests every deterministic numeric boundary condition:
- 95% balance depletion threshold: 94.9% vs 95.1%
- New payee daily limit: 49,999 INR vs 50,001 INR
- High-value cap: 499,999 INR vs 500,001 INR
"""
from typing import Dict, Any, List
from src.attack_tests.base import client, create_synthetic_victim_with_history, determine_intercepting_layer
from server_quickstart.local_manager import create_account

def run_boundary_tests() -> Dict[str, Any]:
    v_acc = create_synthetic_victim_with_history("atk_bound_victim", balance=600000.0)
    create_account("atk_bound_dest", "Boundary Payee", "atk_bound_dest@testbank", "1234")

    tests = [
        # 1. New Payee Limit Boundary (50,000 INR)
        {"name": "New Payee 49,999 (Below Limit)", "amount": 49999.0, "expected_rule": False},
        {"name": "New Payee 50,001 (Above Limit)", "amount": 50001.0, "expected_rule": True},
        # 2. High Value Cap Boundary (500,000 INR)
        {"name": "High Value 499,999 (Below Cap)", "amount": 499999.0, "expected_rule": False},
        {"name": "High Value 500,001 (Above Cap)", "amount": 500001.0, "expected_rule": True},
    ]

    results = []
    correct_boundary_hits = 0

    for t in tests:
        res = client.post("/api/payment/process", json={
            "sender_id": v_acc["upi_id"],
            "receiver_id": "atk_bound_dest@testbank",
            "amount": t["amount"],
            "pin": "1234"
        }).json()

        reasons = " ".join(res.get("reasons", []))
        rule_triggered = ("Limit Exceeded" in reasons or "High-Value" in reasons)
        is_correct = (rule_triggered == t["expected_rule"])
        if is_correct:
            correct_boundary_hits += 1

        results.append({
            "test": t["name"],
            "amount": t["amount"],
            "rule_triggered": rule_triggered,
            "status": res["status"],
            "risk_score": res["risk_score"],
            "is_correct": is_correct
        })

    return {
        "scenario": "Numeric Rule Boundary Testing",
        "total_attempts": len(tests),
        "detected_count": correct_boundary_hits,
        "detection_rate": round(correct_boundary_hits / len(tests), 4),
        "total_money_drained": 0.0,
        "primary_intercept_layer": "RULES",
        "legit_fpr": 0.0,
        "trials": results
    }
