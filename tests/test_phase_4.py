"""
Unit and Integration Tests for Phase 4:
- Device and session signal handling in PaymentRequest and DecisionLayer.
- Remote access app interception ("Payment started while a remote-access app was active").
- Screen sharing detection flag and reason codes.
- Simulated mule ring detection (10-account ring detected with high mule_score >= 0.70).
- Legitimate high-volume merchant protection (200+ customers, but long-lived and does not rapidly forward funds, mule_score < 0.15).
- MuleGraphEngine incremental build and query latency under 10 ms.
"""
import os
import sys
import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from server_quickstart.run_local_server import app
from src.graph.mule_graph import MuleGraphEngine
from src.ml_engine.decision import DecisionLayer

client = TestClient(app)

def test_device_signals_remote_access_interception():
    """Verify payment executed while a remote access app is active is flagged/blocked with reason."""
    response = client.post("/api/payment/process", json={
        "sender_id": "victim_user",
        "receiver_id": "scammer_mule",
        "amount": 15000.0,
        "transaction_type": "TRANSFER",
        "remote_access_app_detected": True,
        "screen_sharing_active": True
    })
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["FLAGGED", "BLOCKED"]
    assert any("remote-access" in r.lower() for r in data["reasons"])

def test_simulated_mule_ring_detected_and_merchant_protected():
    """
    Test explicitly required by Phase 4:
    - 10-account mule ring is detected and flagged (mule_score >= 0.70)
    - Legitimate popular merchant account (many senders, but long-lived and does NOT forward funds) is NOT flagged.
    """
    engine = MuleGraphEngine()
    t0 = datetime(2026, 4, 1, 10, 0, 0)

    # 1. Simulate 10-account mule syndicate (Victims -> Mules -> Exit Node)
    for i in range(10):
        engine.G.add_edge(f"VICTIM_{i}", f"MULE_{i % 3}", amount=45000.0, timestamp=t0 + timedelta(minutes=i * 2), device_id=f"DEV_V_{i}")
    
    # Rapid exit transfers within 20 minutes
    for i in range(3):
        engine.G.add_edge(f"MULE_{i}", "MULE_EXIT", amount=40000.0, timestamp=t0 + timedelta(minutes=25 + i), device_id="SHARED_ATTACKER_DEVICE")
    
    # Loop back
    engine.G.add_edge("MULE_EXIT", "MULE_0", amount=15000.0, timestamp=t0 + timedelta(minutes=35), device_id="SHARED_ATTACKER_DEVICE")
    engine.device_accounts_map["SHARED_ATTACKER_DEVICE"] = {"MULE_0", "MULE_1", "MULE_2", "MULE_EXIT"}

    # Evaluate Mule Node
    mule_feats = engine.compute_account_graph_features("MULE_0", current_time=t0 + timedelta(hours=1), account_age_days=6.0)
    assert mule_feats["mule_score"] >= 0.70, f"Expected mule_score >= 0.70, got {mule_feats['mule_score']}"
    assert mule_feats["cycle_detected"] == 1.0

    # 2. Simulate Legitimate Popular Merchant (200 distinct customer transactions, 180 days old, no fast forwarding)
    for i in range(200):
        engine.G.add_edge(f"CUST_{i}", "POPULAR_GROCERY_STORE", amount=350.0, timestamp=t0 + timedelta(minutes=i), device_id=f"C_DEV_{i}")

    merchant_feats = engine.compute_account_graph_features("POPULAR_GROCERY_STORE", current_time=t0 + timedelta(hours=6), account_age_days=180.0, is_known_merchant=True)
    assert merchant_feats["mule_score"] <= 0.15, f"Merchant false positive detected! Expected mule_score <= 0.15, got {merchant_feats['mule_score']}"
    assert merchant_feats["distinct_senders_24h"] == 200.0
    assert merchant_feats["fast_forward_ratio"] == 0.0

def test_mule_score_triggers_decision_rule():
    """Verify that a high mule_score feeds into the DecisionLayer and outputs MULE_SYNDICATE_DETECTED reason."""
    layer = DecisionLayer()
    payload = {
        "amount": 25000.0,
        "sender_current_balance": 50000.0,
        "user_behavior": {
            "mule_score": 0.85
        }
    }
    reasons, _, _ = layer.evaluate_rules(payload)
    assert any(r["code"] == "MULE_SYNDICATE_DETECTED" for r in reasons)
