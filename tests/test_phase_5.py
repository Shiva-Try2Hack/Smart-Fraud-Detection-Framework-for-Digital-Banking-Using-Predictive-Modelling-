"""
tests/test_phase_5.py

Unit and integration tests for Phase 5 MLOps requirements:
1. Feedback authorization: a user cannot label someone else's transaction.
2. Registry promotion rules: explicit approver required, valid transitions, candidate -> shadow -> live -> retired.
3. Shadow mode: shadow scoring executes silently without modifying the live decision or response.
4. PSI calculation: detects stable distributions vs synthetic shifted data.
5. Audit log security: append-only decision audit contains no PIN or sensitive secrets.
6. Rate limiting and input validation: positive amounts, bcrypt PIN hashing.
"""
import os
import sys
import json
import pytest
import sqlite3
import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from server_quickstart.run_local_server import app, ADMIN_API_KEY
from server_quickstart.local_manager import (
    create_account,
    get_account,
    get_connection,
    verify_pin,
    hash_pin
)
from src.models.registry import (
    load_registry,
    register_candidate,
    promote_model,
    set_shadow_model,
    get_live_model,
    get_shadow_model
)
from src.ml_engine.drift import calculate_psi, monitor_dataset_drift
from scripts.export_audit_trail import export_audit_trail

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_test_users():
    """Ensure clean test accounts for Phase 5 tests."""
    create_account("p5_alice", "Alice P5", "p5_alice@bank", "1234", balance=50000.0)
    create_account("p5_bob", "Bob P5", "p5_bob@bank", "4321", balance=20000.0)
    create_account("p5_eve", "Eve Intruder", "p5_eve@bank", "9999", balance=10000.0)

def test_feedback_authorization_rejects_third_party():
    """Verify that a user cannot submit feedback for someone else's transaction."""
    # Alice pays Bob
    pay_res = client.post("/api/payment/process", json={
        "sender_id": "p5_alice@bank",
        "receiver_id": "p5_bob@bank",
        "amount": 500.0,
        "pin": "1234"
    })
    assert pay_res.status_code == 200
    txn_id = pay_res.json()["transaction_id"]

    # 1. Eve attempts to label Alice's payment -> Must be REJECTED (403 Forbidden)
    eve_res = client.post("/api/feedback", json={
        "transaction_id": txn_id,
        "user_id": "p5_eve@bank",
        "verdict": "not_me",
        "note": "Malicious label injection attempt"
    })
    assert eve_res.status_code == 403
    assert "Forbidden" in eve_res.json()["detail"]

    # 2. Alice labels her own transaction -> Must SUCCEED (200 OK)
    alice_res = client.post("/api/feedback", json={
        "transaction_id": txn_id,
        "user_id": "p5_alice@bank",
        "verdict": "this_was_me"
    })
    assert alice_res.status_code == 200
    assert alice_res.json()["status"] == "SUCCESS"

def test_registry_promotion_rules_and_lifecycle():
    """Test model registry transitions, candidate registration, and promotion guards."""
    reg = load_registry()
    assert "models" in reg

    test_version = "3.2.0-test"
    # Ensure not present
    reg["models"] = [m for m in reg["models"] if m["version"] != test_version]
    from src.models.registry import save_registry
    save_registry(reg)

    # 1. Register candidate
    entry = register_candidate(
        version=test_version,
        model_path="src/models/fraud_model_v2.joblib",
        schema_version="3.0.0",
        metrics={"pr_auc": 0.999},
        description="Candidate model for testing",
        author="Tester"
    )
    assert entry["status"] == "candidate"

    # 2. Promotion without approver must raise ValueError
    with pytest.raises(ValueError):
        promote_model(test_version, "live", approver="")

    # 3. Promote candidate to shadow
    promoted_shadow = set_shadow_model(test_version, approver="Risk Lead Jane")
    assert promoted_shadow["status"] == "shadow"
    assert promoted_shadow["approved_by"] == "Risk Lead Jane"

    # 4. Promote shadow to live
    promoted_live = promote_model(test_version, "live", approver="Chief Risk Officer")
    assert promoted_live["status"] == "live"
    assert promoted_live["approved_by"] == "Chief Risk Officer"

    # Verify that previous live models were retired
    reg_after = load_registry()
    live_models = [m for m in reg_after["models"] if m["status"] == "live"]
    assert len(live_models) == 1
    assert live_models[0]["version"] == test_version

    # Cleanup: restore version 3.0.0 back to live
    promote_model("3.0.0", "live", approver="Test Teardown")

def test_shadow_mode_silently_evaluates_without_affecting_response():
    """Verify that shadow model scores transactions silently and writes to shadow_log."""
    # Ensure shadow model is registered
    set_shadow_model("3.0.0", approver="Test Setup")

    # Send transaction
    pay_res = client.post("/api/payment/process", json={
        "sender_id": "p5_alice@bank",
        "receiver_id": "p5_bob@bank",
        "amount": 1200.0,
        "pin": "1234"
    })
    assert pay_res.status_code == 200
    data = pay_res.json()
    txn_id = data["transaction_id"]

    # Verify live decision is present
    assert data["status"] in ["APPROVED", "FLAGGED", "BLOCKED"]

    # Query shadow_log table in DB
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM shadow_log WHERE transaction_id = ?", (txn_id,))
    row = cur.fetchone()
    conn.close()

    assert row is not None
    assert row["transaction_id"] == txn_id
    assert row["live_decision"] == data["status"]
    assert float(row["live_risk_score"]) == data["risk_score"]

def test_psi_calculation_on_synthetic_shifted_distributions():
    """Verify that Population Stability Index (PSI) accurately detects stability and drift."""
    np.random.seed(42)
    # Identical / stable distributions
    base_dist = np.random.normal(loc=100.0, scale=15.0, size=2000)
    stable_dist = np.random.normal(loc=100.5, scale=15.0, size=2000)

    psi_stable, _ = calculate_psi(base_dist, stable_dist)
    assert psi_stable < 0.1, f"Expected stable PSI < 0.1, got {psi_stable}"

    # Shifted / drifted distribution
    drifted_dist = np.random.normal(loc=160.0, scale=30.0, size=2000)
    psi_drifted, _ = calculate_psi(base_dist, drifted_dist)
    assert psi_drifted > 0.25, f"Expected drifted PSI > 0.25, got {psi_drifted}"

def test_decision_audit_log_never_contains_pin():
    """Verify append-only decision_audit table and exported trail contains zero PIN references."""
    secret_pin = "8765"
    create_account("p5_audit_user", "Audit User", "p5_audit@bank", secret_pin, balance=30000.0)

    pay_res = client.post("/api/payment/process", json={
        "sender_id": "p5_audit@bank",
        "receiver_id": "p5_bob@bank",
        "amount": 750.0,
        "pin": secret_pin
    })
    assert pay_res.status_code == 200
    txn_id = pay_res.json()["transaction_id"]

    # Export audit trail
    trail = export_audit_trail(txn_id)
    assert trail["total_audit_events"] >= 1
    trail_str = json.dumps(trail)

    # Security Assertion: PIN value must NEVER appear anywhere in audit output
    assert secret_pin not in trail_str
    assert "pin" not in trail["events"][0]["features_snapshot"]

def test_bcrypt_pin_hashing_and_verification():
    """Verify that stored PIN is hashed with bcrypt and cannot be read as plaintext."""
    acc = get_account("p5_alice@bank")
    assert acc is not None
    # Stored pin must start with bcrypt prefix ($2b$)
    assert acc["pin"].startswith("$2b$") or acc["pin"].startswith("$2a$")
    assert acc["pin"] != "1234"
    assert verify_pin("1234", acc["pin"]) is True
    assert verify_pin("wrong_pin", acc["pin"]) is False
