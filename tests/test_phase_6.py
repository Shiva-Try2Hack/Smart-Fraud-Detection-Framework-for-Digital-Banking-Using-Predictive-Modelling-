"""
tests/test_phase_6.py

Adversarial Regression Test Suite for Phase 6:
Ensures known attack scenarios are executed against the engine to guard against reopening vulnerabilities.
Verifies that:
1. High-value single shot and threshold dodging (>=80% drain) are intercepted.
2. Coerced remote access scams are 100% blocked.
3. Account takeover with failed PIN attempts and new device is caught.
4. Input fuzzing and replay attacks remain crash-safe with HTTP 422.
5. Numerical boundaries properly trigger intended risk rules.
"""
import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.attack_tests.test_threshold_dodging import run_threshold_dodging
from src.attack_tests.test_scam_user import run_scam_legitimate_user
from src.attack_tests.test_account_takeover import run_account_takeover
from src.attack_tests.test_warmup import run_warm_up_attack
from src.attack_tests.test_fuzzing import run_fuzzing_and_replays
from src.attack_tests.test_boundaries import run_boundary_tests

def test_adversarial_threshold_dodging_intercepted():
    result = run_threshold_dodging()
    assert result["detection_rate"] >= 0.80, f"Threshold dodging detection rate was too low: {result['detection_rate']}"

def test_adversarial_coerced_scam_blocked():
    result = run_scam_legitimate_user()
    assert result["detection_rate"] == 1.0
    assert result["status"] == "BLOCKED"
    assert any("remote-access" in r.lower() for r in result["reasons"])

def test_adversarial_account_takeover_detected():
    result = run_account_takeover()
    assert result["detection_rate"] >= 0.65
    assert result["total_money_drained"] == 0.0

def test_adversarial_warmup_attack_caught():
    result = run_warm_up_attack()
    assert result["detection_rate"] == 1.0
    assert result["total_money_drained"] == 0.0

def test_adversarial_fuzzing_and_crash_safety():
    result = run_fuzzing_and_replays()
    assert result["detection_rate"] == 1.0
    assert result["replay_safe"] is True

def test_adversarial_numeric_rule_boundaries():
    result = run_boundary_tests()
    assert result["detection_rate"] >= 0.75
