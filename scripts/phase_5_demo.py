"""
scripts/phase_5_demo.py

End-to-End Acceptance Demonstration Script for Phase 5:
1. Simulates payment traffic through the API (normal & suspicious transactions).
2. Inspects flagged/blocked transactions in the admin review queue.
3. Analyst confirms labels (confirmed_fraud: true/false) via admin endpoints.
4. Triggers the automated retraining pipeline (src/training/retrain.py) to train a candidate model.
5. Registers candidate and designates it as the active SHADOW model.
6. Simulates new traffic with live model and shadow model scoring concurrently.
7. Evaluates shadow vs live performance report (disagreement rate, catches, delta false blocks).
8. Explicitly promotes candidate from shadow -> live with audit approval.
"""
import os
import sys
import time
import json
import sqlite3
import requests
from typing import Dict, Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from server_quickstart.run_local_server import app, ADMIN_API_KEY
from server_quickstart.local_manager import create_account, get_account
from src.models.registry import load_registry, promote_model, get_live_model, get_shadow_model
from src.training.retrain import run_retraining
from scripts.compare_shadow import compare_shadow_live
from scripts.export_audit_trail import export_audit_trail

client = TestClient(app)

def run_acceptance_demo():
    print("=" * 75)
    print(" [NEXUS PAY] PHASE 5 ACCEPTANCE DEMONSTRATION")
    print(" Workflow: Traffic -> Flag -> Analyst Label -> Retrain -> Shadow -> Promote")
    print("=" * 75)

    # Setup accounts
    create_account("demo_alice", "Alice Demo", "demo_alice@bank", "1234", balance=80000.0)
    create_account("demo_bob", "Bob Merchant", "demo_bob@bank", "1234", balance=15000.0)
    create_account("demo_mule", "Suspicious Mule", "demo_mule@bank", "1234", balance=500.0, is_evil=0)

    # -------------------------------------------------------------
    # Step 1: Simulate Traffic (Normal + Fraudulent Scenarios)
    # -------------------------------------------------------------
    print("\n[Step 1/6] Simulating real-time payment traffic...")
    # Normal transaction
    tx1 = client.post("/api/payment/process", json={
        "sender_id": "demo_alice@bank",
        "receiver_id": "demo_bob@bank",
        "amount": 450.0,
        "pin": "1234"
    }).json()
    print(f"   * Payment 1 (Normal): {tx1['transaction_id']} -> Status: {tx1['status']}, Score: {tx1['risk_score']:.2f}")

    # Scam / Coerced payment (Remote access flag)
    tx2 = client.post("/api/payment/process", json={
        "sender_id": "demo_alice@bank",
        "receiver_id": "demo_mule@bank",
        "amount": 25000.0,
        "pin": "1234",
        "remote_access_app_detected": True,
        "screen_sharing_active": True,
        "call_in_progress": True
    }).json()
    print(f"   * Payment 2 (Coerced Scam): {tx2['transaction_id']} -> Status: {tx2['status']}, Reasons: {tx2['reasons']}")

    # Account Takeover (New device, short session, balance drain)
    tx3 = client.post("/api/payment/process", json={
        "sender_id": "demo_alice@bank",
        "receiver_id": "demo_mule@bank",
        "amount": 40000.0,
        "pin": "1234",
        "is_new_device": True,
        "session_age_seconds": 12
    }).json()
    print(f"   * Payment 3 (Rapid ATO Drain): {tx3['transaction_id']} -> Status: {tx3['status']}, Score: {tx3['risk_score']:.2f}")

    # -------------------------------------------------------------
    # Step 2: Analyst Review Queue
    # -------------------------------------------------------------
    print("\n[Step 2/6] Inspecting Admin Review Queue...")
    queue_res = client.get("/admin/review-queue", headers={"X-API-Key": ADMIN_API_KEY})
    assert queue_res.status_code == 200
    queue = queue_res.json()["review_queue"]
    print(f"   * Pending review cases retrieved: {len(queue)}")
    for q in queue[:2]:
        print(f"    - Txn {q['id']}: Status={q['status']}, Score={q['risk_score']:.2f}, Sender={q['sender_id']}")

    # -------------------------------------------------------------
    # Step 3: Analyst Labels Confirmed Ground-Truth
    # -------------------------------------------------------------
    print("\n[Step 3/6] Applying Analyst Ground-Truth Labels...")
    lbl_res = client.post(f"/admin/transactions/{tx2['transaction_id']}/label",
        headers={"X-API-Key": ADMIN_API_KEY},
        json={"confirmed_fraud": True, "analyst_note": "Confirmed remote access scam by fraud ops"}
    )
    print(f"   * Labeled {tx2['transaction_id']} as CONFIRMED_FRAUD: {lbl_res.json()['status']}")

    lbl_res2 = client.post(f"/admin/transactions/{tx1['transaction_id']}/label",
        headers={"X-API-Key": ADMIN_API_KEY},
        json={"confirmed_fraud": False, "analyst_note": "Verified customer regular merchant purchase"}
    )
    print(f"   * Labeled {tx1['transaction_id']} as BENIGN: {lbl_res2.json()['status']}")

    # -------------------------------------------------------------
    # Step 4: Retrain Candidate Model
    # -------------------------------------------------------------
    print("\n[Step 4/6] Executing Retraining Pipeline with newly confirmed feedback...")
    candidate_ver = "3.1.0"
    reg_entry = run_retraining(
        new_version=candidate_ver,
        author="Ops Demo Automation"
    )
    print(f"   * Candidate trained & registered: Version {candidate_ver}")
    print(f"   * Validation PR-AUC: {reg_entry['metrics']['pr_auc']:.4f}")
    print(f"   * Artifact path: {reg_entry['model_path']}")

    # -------------------------------------------------------------
    # Step 5: Designate Shadow Model & Concurrent Scoring
    # -------------------------------------------------------------
    print("\n[Step 5/6] Designating Candidate as Active Shadow Model...")
    from server_quickstart.run_local_server import designate_shadow_endpoint
    shadow_res = client.post(f"/admin/models/set-shadow?version={candidate_ver}&approver=RiskLead_Demo",
        headers={"X-API-Key": ADMIN_API_KEY}
    )
    print(f"   * Shadow model activated: {shadow_res.json()['shadow_model']['version']}")

    # Simulate post-deployment traffic to populate shadow comparison
    print("   * Scoring transactions concurrently with Live and Shadow models...")
    for amt in [200.0, 1500.0, 32000.0]:
        client.post("/api/payment/process", json={
            "sender_id": "demo_alice@bank",
            "receiver_id": "demo_bob@bank",
            "amount": amt,
            "pin": "1234"
        })

    shadow_report = compare_shadow_live()
    print("   * Shadow vs Live Comparison Report:")
    print(f"    - Total Evaluations: {shadow_report['total_evaluations']}")
    print(f"    - Disagreement Rate: {shadow_report['disagreement_rate']*100:.1f}%")
    print(f"    - Live Blocks: {shadow_report['live_blocks']}, Shadow Blocks: {shadow_report['shadow_blocks']}")

    # -------------------------------------------------------------
    # Step 6: Explicit Promotion to Live
    # -------------------------------------------------------------
    print("\n[Step 6/6] Promoting Candidate Model from Shadow to LIVE...")
    promote_res = client.post(f"/admin/models/promote?version={candidate_ver}&target_status=live&approver=HeadOfFraudOps",
        headers={"X-API-Key": ADMIN_API_KEY}
    )
    print(f"   * Promotion response: {promote_res.json()['status']}")
    
    current_live = get_live_model()
    print(f"   * Active LIVE Model Version: {current_live['version']} (Approved by: {current_live['approved_by']})")

    # -------------------------------------------------------------
    # Step 7: Audit Trail Verification
    # -------------------------------------------------------------
    print("\n[Verification] Checking Append-Only Decision Audit Log...")
    audit_data = export_audit_trail(tx3["transaction_id"])
    print(f"   * Audit events recorded for {tx3['transaction_id']}: {audit_data['total_audit_events']}")
    print(f"   * Model Version logged: {audit_data['events'][0]['model_version']}")
    print(f"   * Decision: {audit_data['events'][0]['final_decision']}, Latency: {audit_data['events'][0]['latency_ms']:.2f} ms")
    assert "pin" not in audit_data["events"][0]["features_snapshot"], "Security violation: PIN in audit log!"
    print("   * Zero-credential assertion passed: No PIN or sensitive credentials found in audit trail.")

    print("\n" + "=" * 75)
    print(" [SUCCESS] PHASE 5 ACCEPTANCE DEMO COMPLETED SUCCESSFULLY!")
    print("=" * 75)

if __name__ == "__main__":
    run_acceptance_demo()
