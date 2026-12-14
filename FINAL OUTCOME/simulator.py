"""Aegis Risk Engine — Payment Simulation Software (CLI).

Simulates normal and fraudulent payment scenarios, scores them with Aegis-1,
and stores results in nexus_final.db for inspection on the web portal.
"""

from __future__ import annotations

import argparse
import uuid
from datetime import datetime, timezone
from typing import Any

from aegis_model import score_transaction
from db import get_recent_history, init_db, save_transaction

PRESETS: dict[str, dict[str, Any]] = {
    "normal": {
        "sender_id": "Shiva",
        "receiver_id": "Prasad",
        "amount": 2450.0,
        "sender_balance": 150000.0,
        "spending_dna_ratio": 0.9,
        "behavior_shift_7d_30d": 0.05,
        "profile_confidence": 0.92,
        "txn_count_1m": 1,
        "txn_count_1h": 1,
        "txn_count_24h": 2,
        "amount_sum_24h": 4200.0,
        "is_new_payee": 0,
        "payee_trust_score": 0.92,
        "remote_access_flag": 0,
        "scam_pressure_score": 0.05,
        "device_session_risk": 0.05,
        "behavioral_biometrics_risk": 0.08,
        "sequence_escalation_score": 0.0,
        "is_structuring": 0,
        "shared_device_accounts": 1,
    },
    "ato": {
        "sender_id": "Minal",
        "receiver_id": "Vikram_Mule",
        "amount": 85000.0,
        "sender_balance": 95000.0,
        "spending_dna_ratio": 5.5,
        "behavior_shift_7d_30d": 0.85,
        "profile_confidence": 0.88,
        "txn_count_1m": 3,
        "txn_count_1h": 6,
        "txn_count_24h": 8,
        "amount_sum_24h": 140000.0,
        "is_new_payee": 1,
        "payee_trust_score": 0.12,
        "remote_access_flag": 0,
        "scam_pressure_score": 0.65,
        "device_session_risk": 0.90,
        "behavioral_biometrics_risk": 0.82,
        "sequence_escalation_score": 0.45,
        "is_structuring": 0,
        "shared_device_accounts": 4,
    },
    "coerced_scam": {
        "sender_id": "Sayali",
        "receiver_id": "Rohan_Scam",
        "amount": 105000.0,
        "sender_balance": 110000.0,
        "spending_dna_ratio": 4.8,
        "behavior_shift_7d_30d": 0.72,
        "profile_confidence": 0.90,
        "txn_count_1m": 1,
        "txn_count_1h": 2,
        "txn_count_24h": 2,
        "amount_sum_24h": 105000.0,
        "is_new_payee": 1,
        "payee_trust_score": 0.08,
        "remote_access_flag": 1,
        "scam_pressure_score": 0.92,
        "device_session_risk": 0.30,
        "behavioral_biometrics_risk": 0.75,
        "sequence_escalation_score": 0.35,
        "is_structuring": 0,
        "shared_device_accounts": 1,
    },
    "structuring": {
        "sender_id": "Prathamesh",
        "receiver_id": "Karan_Phish",
        "amount": 49500.0,
        "sender_balance": 135000.0,
        "spending_dna_ratio": 3.2,
        "behavior_shift_7d_30d": 0.70,
        "profile_confidence": 0.85,
        "txn_count_1m": 3,
        "txn_count_1h": 5,
        "txn_count_24h": 7,
        "amount_sum_24h": 247500.0,
        "is_new_payee": 1,
        "payee_trust_score": 0.22,
        "remote_access_flag": 0,
        "scam_pressure_score": 0.68,
        "device_session_risk": 0.60,
        "behavioral_biometrics_risk": 0.65,
        "sequence_escalation_score": 0.85,
        "is_structuring": 1,
        "shared_device_accounts": 2,
    },
    "mule_ring": {
        "sender_id": "Prasad",
        "receiver_id": "Arjun_Syndicate",
        "amount": 64000.0,
        "sender_balance": 120000.0,
        "spending_dna_ratio": 4.1,
        "behavior_shift_7d_30d": 0.78,
        "profile_confidence": 0.82,
        "txn_count_1m": 2,
        "txn_count_1h": 4,
        "txn_count_24h": 6,
        "amount_sum_24h": 128000.0,
        "is_new_payee": 1,
        "payee_trust_score": 0.10,
        "remote_access_flag": 0,
        "scam_pressure_score": 0.55,
        "device_session_risk": 0.65,
        "behavioral_biometrics_risk": 0.55,
        "sequence_escalation_score": 0.60,
        "is_structuring": 0,
        "shared_device_accounts": 5,
    },
}


def simulate_payment(payload: dict[str, Any], scenario: str = "custom") -> dict[str, Any]:
    """Score a simulated payment with Aegis-1 and persist it."""
    init_db()
    txn = dict(payload)
    txn["balance_depletion_ratio"] = round(
        float(txn["amount"]) / max(float(txn["sender_balance"]), 1.0), 4
    )

    history = get_recent_history(limit=200)
    result = score_transaction(txn, history=history)

    txn_id = f"TXN-{uuid.uuid4().hex[:10].upper()}"
    record = {
        "txn_id": txn_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sender_id": txn["sender_id"],
        "receiver_id": txn["receiver_id"],
        "amount": txn["amount"],
        "sender_balance": txn["sender_balance"],
        "scenario": scenario,
        "decision": result.decision,
        "risk_score": result.risk_score,
        "ml_probability": result.ml_probability,
        "anomaly_score": result.anomaly_score,
        "rule_triggers": result.rule_triggers,
        "reason_codes": result.reason_codes,
        "layer_scores": result.layer_scores,
        "features": txn,
        "model_name": result.model_name,
        "model_version": result.model_version,
    }
    save_transaction(record)
    return record


def _print_result(rec: dict[str, Any]) -> None:
    print(f"\n[{rec['txn_id']}] {rec['sender_id']} -> {rec['receiver_id']} | INR {rec['amount']:,.2f}")
    print(f"  Decision : {rec['decision']} (Risk: {rec['risk_score']:.4f} | {rec['model_name']} v{rec['model_version']})")
    if rec["rule_triggers"]:
        print(f"  Rules    : {', '.join(rec['rule_triggers'])}")
    if rec["reason_codes"]:
        top = "; ".join(f"{r['label']} ({r['impact']:+.3f})" for r in rec["reason_codes"][:3])
        print(f"  Reasons  : {top}")


def _ask(prompt: str, default: Any, cast: type) -> Any:
    raw = input(f"{prompt} [{default}]: ").strip()
    return cast(raw) if raw else default


def _interactive() -> None:
    print("=== Aegis Risk Engine — Payment Simulator (Aegis-1) ===")
    while True:
        print("\nPresets: normal, ato, coerced_scam, structuring, mule_ring, custom")
        choice = input("Choose scenario [custom]: ").strip().lower() or "custom"

        if choice in PRESETS:
            rec = simulate_payment(PRESETS[choice], scenario=choice)
            _print_result(rec)
        else:
            custom = dict(PRESETS["normal"])
            custom["sender_id"] = _ask("Sender ID", "USR_2001", str)
            custom["receiver_id"] = _ask("Receiver ID", "MERCH_100", str)
            custom["amount"] = _ask("Amount (INR)", 5000.0, float)
            custom["sender_balance"] = _ask("Sender Balance (INR)", 50000.0, float)
            custom["is_new_payee"] = _ask("New Payee? (0/1)", 0, int)
            custom["payee_trust_score"] = _ask("Payee Trust Score (0.0-1.0)", 0.8, float)
            custom["remote_access_flag"] = _ask("Remote Access Active? (0/1)", 0, int)
            custom["ip_asn_mismatch"] = _ask("IP/ASN Mismatch? (0/1)", 0, int)
            custom["timezone_offset_diff"] = _ask("Timezone Offset Diff (hrs)", 0, int)
            custom["device_fingerprint_new"] = _ask("New Device Fingerprint? (0/1)", 0, int)
            custom["form_fill_ms"] = _ask("Form Fill Time (ms)", 3500.0, float)
            custom["txn_count_1m"] = _ask("Txns in last 1 min", 1, int)
            custom["txn_count_1h"] = _ask("Txns in last 1 hour", 1, int)
            custom["txn_count_24h"] = _ask("Txns in last 24 hours", 2, int)
            custom["amount_sum_24h"] = _ask("24h Spend Sum (INR)", custom["amount"], float)
            custom["amount_zscore_30d"] = _ask("30d Amount Z-Score", 0.5, float)
            custom["hour_deviation"] = _ask("Hour Deviation (0.0-1.0)", 0.1, float)
            custom["is_structuring"] = _ask("Structuring Pattern? (0/1)", 0, int)
            custom["shared_device_accounts"] = _ask("Shared Device Accounts", 1, int)

            rec = simulate_payment(custom, scenario="custom")
            _print_result(rec)

        again = input("\nSimulate another payment? [y/N]: ").strip().lower()
        if again != "y":
            break


def main() -> None:
    parser = argparse.ArgumentParser(description="Aegis Risk Engine Payment Simulator")
    parser.add_argument(
        "--scenario",
        choices=[*PRESETS.keys(), "batch"],
        help="Run a preset scenario or 'batch' to simulate all 5.",
    )
    parser.add_argument("--sender", help="Sender ID for custom CLI payment")
    parser.add_argument("--receiver", help="Receiver ID for custom CLI payment")
    parser.add_argument("--amount", type=float, help="Amount (INR) for custom CLI payment")
    parser.add_argument("--balance", type=float, help="Sender balance (INR)")
    parser.add_argument("--new-payee", type=int, choices=[0, 1], help="New payee flag (0/1)")
    parser.add_argument("--remote-access", type=int, choices=[0, 1], help="Remote access flag (0/1)")
    parser.add_argument("--ip-mismatch", type=int, choices=[0, 1], help="IP/ASN mismatch flag (0/1)")
    parser.add_argument("--structuring", type=int, choices=[0, 1], help="Structuring flag (0/1)")
    args = parser.parse_args()

    if args.scenario == "batch":
        for name, payload in PRESETS.items():
            rec = simulate_payment(payload, scenario=name)
            _print_result(rec)
    elif args.scenario:
        rec = simulate_payment(PRESETS[args.scenario], scenario=args.scenario)
        _print_result(rec)
    elif args.amount is not None or args.sender or args.receiver:
        custom = dict(PRESETS["normal"])
        if args.sender:
            custom["sender_id"] = args.sender
        if args.receiver:
            custom["receiver_id"] = args.receiver
        if args.amount is not None:
            custom["amount"] = args.amount
        if args.balance is not None:
            custom["sender_balance"] = args.balance
        if args.new_payee is not None:
            custom["is_new_payee"] = args.new_payee
        if args.remote_access is not None:
            custom["remote_access_flag"] = args.remote_access
        if args.ip_mismatch is not None:
            custom["ip_asn_mismatch"] = args.ip_mismatch
        if args.structuring is not None:
            custom["is_structuring"] = args.structuring
        rec = simulate_payment(custom, scenario="custom")
        _print_result(rec)
    else:
        _interactive()


if __name__ == "__main__":
    main()

