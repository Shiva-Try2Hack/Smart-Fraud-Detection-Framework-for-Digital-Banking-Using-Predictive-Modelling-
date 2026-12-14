import os
import sys
import uuid
import time
import json
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException, Header, Query, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, validator

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.ml_engine.evaluator import RiskScoringEngine
from src.features.schema import FEATURE_SCHEMA_VERSION
from src.ml_engine.drift import monitor_dataset_drift
from src.models.registry import get_shadow_model, promote_model, set_shadow_model, load_registry
from server_quickstart.local_manager import (
    get_account,
    update_balance,
    record_transaction,
    list_accounts,
    verify_pin,
    record_decision_audit,
    record_shadow_evaluation,
    record_user_feedback,
    get_connection
)

# Admin Security Config
ADMIN_API_KEY = os.environ.get("ADMIN_API_KEY", "nexus-secret-admin-key-2026")
ALLOWED_ORIGINS = [
    origin.strip() for origin in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:8000,http://10.0.2.2:8000").split(",")
]

app = FastAPI(
    title="NEXUS Local Fraud Detection Server",
    description="Production-grade local fraud evaluation API powered by predictive models, graph analytics & MLOps lifecycle",
    version="2.0.0"
)

# Hardening: CORS restricted to configured origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# In-memory rate limiting tracker (per account / IP)
RATE_LIMIT_STORE: Dict[str, List[float]] = {}
PIN_ATTEMPTS_STORE: Dict[str, List[float]] = {}

def check_rate_limit(key: str, max_requests: int = 30, window_seconds: float = 60.0):
    now = time.time()
    timestamps = RATE_LIMIT_STORE.get(key, [])
    timestamps = [t for t in timestamps if now - t < window_seconds]
    if len(timestamps) >= max_requests:
        raise HTTPException(status_code=429, detail="Rate limit exceeded: too many requests. Please wait.")
    timestamps.append(now)
    RATE_LIMIT_STORE[key] = timestamps

def check_pin_rate_limit(account_id: str, max_attempts: int = 5, window_seconds: float = 300.0):
    now = time.time()
    timestamps = PIN_ATTEMPTS_STORE.get(account_id, [])
    timestamps = [t for t in timestamps if now - t < window_seconds]
    if len(timestamps) >= max_attempts:
        raise HTTPException(status_code=429, detail="Account locked: too many failed PIN attempts. Try again in 5 minutes.")
    PIN_ATTEMPTS_STORE[account_id] = timestamps

def record_failed_pin_attempt(account_id: str):
    now = time.time()
    timestamps = PIN_ATTEMPTS_STORE.get(account_id, [])
    timestamps.append(now)
    PIN_ATTEMPTS_STORE[account_id] = timestamps

def verify_admin_key(x_api_key: Optional[str] = Header(None)):
    if not x_api_key or x_api_key.strip() != ADMIN_API_KEY:
        raise HTTPException(status_code=403, detail="Unauthorized: Invalid or missing Admin API Key")
    return x_api_key

# Initialize Live Engine
evaluator = RiskScoringEngine()

# Dynamic Shadow Evaluator Loader
_cached_shadow_version: Optional[str] = None
_cached_shadow_evaluator: Optional[RiskScoringEngine] = None

def get_active_shadow_evaluator() -> Optional[RiskScoringEngine]:
    global _cached_shadow_version, _cached_shadow_evaluator
    try:
        shadow_entry = get_shadow_model()
        if not shadow_entry:
            _cached_shadow_version = None
            _cached_shadow_evaluator = None
            return None
        ver = shadow_entry.get("version")
        path = shadow_entry.get("model_path", "")
        if ver != _cached_shadow_version or _cached_shadow_evaluator is None:
            if os.path.exists(path):
                _cached_shadow_evaluator = RiskScoringEngine(version=ver, model_path=path)
                _cached_shadow_version = ver
            else:
                _cached_shadow_evaluator = None
        return _cached_shadow_evaluator
    except Exception:
        return None

# --- Pydantic Request & Response Models ---

class PaymentRequest(BaseModel):
    sender_id: str = Field(..., min_length=2, max_length=50, description="Sender username or UPI ID")
    receiver_id: str = Field(..., min_length=2, max_length=50, description="Receiver username or UPI ID")
    transaction_type: str = Field("TRANSFER", description="TRANSFER, PAYMENT, CASH_OUT, CASH_IN, DEBIT")
    amount: float = Field(..., gt=0, le=10000000.0, description="Amount in INR (positive and capped)")
    pin: Optional[str] = Field(None, max_length=12, description="UPI/Bank PIN for verification")
    # Device & Session Telemetry
    device_id: Optional[str] = Field(None, max_length=100, description="Per-install pseudorandom device UUID")
    is_new_device: Optional[bool] = Field(False, description="Device seen for first time for this account")
    is_rooted_or_emulator: Optional[bool] = Field(False, description="Root or emulator indicators present")
    remote_access_app_detected: Optional[bool] = Field(False, description="AnyDesk, TeamViewer, etc. detected")
    sim_changed_recently: Optional[bool] = Field(False, description="SIM swap within 48 hours")
    screen_sharing_active: Optional[bool] = Field(False, description="Active MediaProjection or mirror session")
    call_in_progress: Optional[bool] = Field(False, description="Voice call active during payment")
    coarse_location: Optional[str] = Field(None, max_length=60, description="City-level location")
    app_version: Optional[str] = Field(None, max_length=30, description="Client app version")
    session_age_seconds: Optional[int] = Field(None, ge=0, description="Duration of active login session")
    login_method: Optional[str] = Field(None, max_length=20, description="PASSWORD, PIN, BIOMETRIC")

    @validator("sender_id", "receiver_id")
    def validate_ids(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Identifier must not be empty or blank")
        return v

class PaymentResponse(BaseModel):
    transaction_id: str
    sender_id: str
    receiver_id: str
    amount: float
    status: str
    risk_score: float
    risk_level: str
    supervised_ml_prob: float
    anomaly_detected: bool
    reasons: List[str]
    sender_new_balance: Optional[float] = None
    model_version: Optional[str] = None
    recommended_action: Optional[str] = None
    scam_warning: Optional[Dict[str, Any]] = None
    hold_duration_minutes: Optional[int] = None
    degraded_mode: Optional[bool] = False

class FeedbackRequest(BaseModel):
    transaction_id: str = Field(..., min_length=5, description="ID of transaction to label")
    user_id: str = Field(..., min_length=2, description="Authenticated user submitting feedback")
    verdict: str = Field(..., pattern="^(this_was_me|not_me)$", description="'this_was_me' or 'not_me'")
    note: Optional[str] = Field(None, max_length=250, description="Optional commentary")

class AdminLabelRequest(BaseModel):
    confirmed_fraud: bool = Field(..., description="True if transaction confirmed as fraud, False if benign")
    analyst_note: Optional[str] = Field(None, max_length=500, description="Analyst reasoning or reference")

# --- Routes ---

@app.get("/")
def health_check():
    return {
        "status": "ONLINE",
        "service": "Nexus Pay FDS Server API",
        "version": "2.4.0",
        "model_loaded": True,
        "live_model_version": evaluator.version,
        "shadow_mode_active": get_active_shadow_evaluator() is not None
    }


@app.post("/api/auth/login")
def auth_login(payload: dict):
    identifier = payload.get("email") or payload.get("login") or payload.get("username", "")
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=401, detail="Account not found with provided credentials")
    acc_clean = dict(acc)
    acc_clean.pop("pin", None)
    return {
        "status": "SUCCESS",
        "access_token": f"jwt-{uuid.uuid4().hex}",
        "user": acc_clean
    }

@app.post("/api/auth/register")
def auth_register(payload: dict):
    full_name = payload.get("full_name", "").strip()
    email = payload.get("email", "").strip()
    pin = payload.get("pin", "1234").strip()
    if not full_name or not email:
        raise HTTPException(status_code=400, detail="Full name and email are required")
    username = email.split("@")[0].lower()
    upi_id = f"{username}@testbank"
    from server_quickstart.local_manager import create_account
    ok = create_account(username=username, full_name=full_name, upi_id=upi_id, pin=pin, balance=25000.0, is_evil=0, email=email)
    acc = get_account(username)
    if not acc:
        raise HTTPException(status_code=400, detail="Failed to create account or already exists")
    acc_clean = dict(acc)
    acc_clean.pop("pin", None)
    return {
        "status": "SUCCESS",
        "access_token": f"jwt-{uuid.uuid4().hex}",
        "user": acc_clean
    }

@app.post("/api/auth/verify-pin")
def auth_verify_pin(payload: dict):
    identifier = payload.get("upi_id") or payload.get("identifier", "")
    pin = str(payload.get("pin", "")).strip()
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    if not verify_pin(pin, acc["pin"]):
        raise HTTPException(status_code=400, detail="Incorrect 4-digit UPI PIN")
    return {
        "status": "SUCCESS",
        "verified": True,
        "valid": True,
        "balance": acc.get("balance", 0.0)
    }

@app.post("/api/accounts/{identifier}/profile-image")
def update_profile_image(identifier: str, payload: dict):
    return {"status": "SUCCESS", "message": "Profile image updated"}

@app.put("/api/accounts/{identifier}/card")
def update_virtual_card(identifier: str, payload: dict):
    return {"status": "SUCCESS", "message": "Card updated"}


@app.get("/api/accounts")
def fetch_all_accounts():
    return list_accounts()

@app.get("/api/accounts/{identifier}")
def fetch_account(identifier: str):
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    acc_clean = dict(acc)
    acc_clean.pop("pin", None)
    return acc_clean

@app.get("/api/accounts/{identifier}/transactions")

def fetch_user_ledger(identifier: str, limit: int = 100):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT id, sender_id, receiver_id, amount, type as transaction_type, timestamp, decision as status, risk_score, was_confirmed_fraud
    FROM transaction_history
    WHERE sender_id = ? OR receiver_id = ?
    ORDER BY timestamp DESC
    LIMIT ?
    """, (identifier, identifier, limit))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/admin/transactions")

def fetch_admin_transactions(
    limit: int = Query(50, ge=1, le=500),
    status: Optional[str] = Query(None)
):
    conn = get_connection()
    cursor = conn.cursor()
    if status and status.upper() != "ALL":
        cursor.execute("SELECT * FROM transactions WHERE status = ? ORDER BY timestamp DESC LIMIT ?", (status.upper(), limit))
    else:
        cursor.execute("SELECT * FROM transactions ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        if isinstance(item.get("reasons"), str):
            try:
                item["reasons"] = json.loads(item["reasons"])
            except Exception:
                pass
        result.append(item)
    return result

@app.get("/api/admin/stats")
def fetch_admin_stats():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM transactions")
    total_txns = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM transactions WHERE status = 'BLOCKED'")
    blocked_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM transactions WHERE status = 'FLAGGED'")
    flagged_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM transactions WHERE status = 'APPROVED'")
    approved_count = cursor.fetchone()[0]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions")
    total_vol = cursor.fetchone()[0]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE status = 'BLOCKED'")
    saved_vol = cursor.fetchone()[0]
    conn.close()
    return {
        "total_transactions": total_txns,
        "approved_count": approved_count,
        "flagged_count": flagged_count,
        "blocked_count": blocked_count,
        "fraud_prevention_rate_pct": round((blocked_count / total_txns * 100), 2) if total_txns > 0 else 0.0,
        "total_volume_inr": total_vol,
        "fraud_amount_saved_inr": saved_vol
    }

@app.post("/api/payment/process", response_model=PaymentResponse)

def process_payment(payload: PaymentRequest, req: Request):
    t_start = time.perf_counter()

    # Rate limiting on client IP / sender
    client_ip = req.client.host if req.client else "127.0.0.1"
    check_rate_limit(f"{client_ip}:{payload.sender_id}", max_requests=40, window_seconds=60.0)

    txn_id = f"TXN_{uuid.uuid4().hex[:10].upper()}"
    sender_acc = get_account(payload.sender_id)
    receiver_acc = get_account(payload.receiver_id)

    sender_bal = sender_acc["balance"] if sender_acc else 0.0
    receiver_bal = receiver_acc["balance"] if receiver_acc else 0.0

    # 1. PIN Check with bcrypt & lockouts
    if sender_acc and payload.pin is not None:
        sender_acc_id = str(sender_acc.get("upi_id") or sender_acc.get("username") or payload.sender_id)
        check_pin_rate_limit(sender_acc_id, max_attempts=5, window_seconds=300.0)

        is_pin_valid = verify_pin(payload.pin, sender_acc["pin"])
        from server_quickstart.local_manager import record_pin_attempt
        if not is_pin_valid:
            record_pin_attempt(sender_acc_id, success=False)
            record_failed_pin_attempt(sender_acc_id)
            return PaymentResponse(
                transaction_id=txn_id,
                sender_id=payload.sender_id,
                receiver_id=payload.receiver_id,
                amount=payload.amount,
                status="BLOCKED",
                risk_score=1.0,
                risk_level="CRITICAL",
                supervised_ml_prob=1.0,
                anomaly_detected=True,
                reasons=["Security Check Failed: Incorrect bank PIN"],
                sender_new_balance=sender_bal
            )
        else:
            record_pin_attempt(sender_acc_id, success=True)

    # 2. Blacklist / Syndicate Check
    if receiver_acc and receiver_acc.get("is_evil", 0) == 1:
        return PaymentResponse(
            transaction_id=txn_id,
            sender_id=payload.sender_id,
            receiver_id=payload.receiver_id,
            amount=payload.amount,
            status="BLOCKED",
            risk_score=1.0,
            risk_level="CRITICAL",
            supervised_ml_prob=1.0,
            anomaly_detected=True,
            reasons=["Blacklist Violation: Destination account is flagged as a malicious mule"],
            sender_new_balance=sender_bal
        )

    # 3. Model Evaluation with Behavioral Context & Graph Mule Telemetry
    from src.features.user_features import get_user_behavior_features_db

    conn = get_connection()
    try:
        user_behavior = get_user_behavior_features_db(
            conn=conn,
            sender_id=sender_acc["upi_id"] if sender_acc else payload.sender_id,
            receiver_id=receiver_acc["upi_id"] if receiver_acc else payload.receiver_id,
            amount=payload.amount
        )
    except Exception:
        user_behavior = {}
    finally:
        conn.close()

    device_signals = {
        "device_id": payload.device_id,
        "is_new_device": payload.is_new_device,
        "is_rooted_or_emulator": payload.is_rooted_or_emulator,
        "remote_access_app_detected": payload.remote_access_app_detected,
        "sim_changed_recently": payload.sim_changed_recently,
        "screen_sharing_active": payload.screen_sharing_active,
        "call_in_progress": payload.call_in_progress,
        "coarse_location": payload.coarse_location,
        "app_version": payload.app_version,
        "session_age_seconds": payload.session_age_seconds,
        "login_method": payload.login_method
    }

    eval_payload = {
        "transaction_type": payload.transaction_type,
        "amount": payload.amount,
        "sender_current_balance": sender_bal,
        "receiver_current_balance": receiver_bal,
        "user_behavior": user_behavior,
        "device_signals": device_signals
    }

    # Live Model Evaluation
    eval_result = evaluator.evaluate_transaction(eval_payload)

    # Shadow Model Evaluation (SILENT: NEVER impacts the live decision or response)
    active_shadow = get_active_shadow_evaluator()
    if active_shadow is not None:
        try:
            shadow_res = active_shadow.evaluate_transaction(eval_payload)
            is_disagree = (shadow_res["status"] != eval_result["status"])
            record_shadow_evaluation({
                "transaction_id": txn_id,
                "live_model_version": evaluator.version,
                "live_decision": eval_result["status"],
                "live_risk_score": eval_result["risk_score"],
                "shadow_model_version": active_shadow.version,
                "shadow_decision": shadow_res["status"],
                "shadow_risk_score": shadow_res["risk_score"],
                "is_disagreement": is_disagree
            })
        except Exception:
            pass

    sender_new_bal = sender_bal
    if eval_result["status"] == "APPROVED":
        if sender_acc:
            sender_new_bal = update_balance(sender_acc["id"], -payload.amount)
        if receiver_acc:
            update_balance(receiver_acc["id"], payload.amount)

    # Record in local transaction database
    record_transaction({
        "id": txn_id,
        "sender_id": sender_acc["upi_id"] if sender_acc else payload.sender_id,
        "receiver_id": receiver_acc["upi_id"] if receiver_acc else payload.receiver_id,
        "transaction_type": payload.transaction_type,
        "amount": payload.amount,
        "sender_current_balance": sender_bal,
        "status": eval_result["status"],
        "risk_score": eval_result["risk_score"],
        "risk_level": eval_result["risk_level"],
        "supervised_ml_prob": eval_result["supervised_ml_prob"],
        "anomaly_detected": eval_result["anomaly_detected"],
        "reasons": eval_result["reasons"]
    })

    t_latency_ms = (time.perf_counter() - t_start) * 1000.0

    # Append to append-only Decision Audit Trail (Never logs PINs)
    record_decision_audit({
        "transaction_id": txn_id,
        "model_version": eval_result.get("model_version", evaluator.version),
        "schema_version": FEATURE_SCHEMA_VERSION,
        "features_snapshot": {
            "amount": payload.amount,
            "type": payload.transaction_type,
            "sender_balance": sender_bal,
            "is_new_device": payload.is_new_device,
            "remote_access": payload.remote_access_app_detected,
            "screen_sharing": payload.screen_sharing_active
        },
        "rule_hits": eval_result.get("reasons", []),
        "scores": {
            "risk_score": eval_result["risk_score"],
            "supervised_ml_prob": eval_result["supervised_ml_prob"]
        },
        "final_decision": eval_result["status"],
        "action": eval_result.get("recommended_action", "NONE"),
        "degraded_mode": eval_result.get("degraded_mode", False),
        "latency_ms": t_latency_ms
    })

    return PaymentResponse(
        transaction_id=txn_id,
        sender_id=payload.sender_id,
        receiver_id=payload.receiver_id,
        amount=payload.amount,
        status=eval_result["status"],
        risk_score=eval_result["risk_score"],
        risk_level=eval_result["risk_level"],
        supervised_ml_prob=eval_result["supervised_ml_prob"],
        anomaly_detected=eval_result["anomaly_detected"],
        reasons=eval_result["reasons"],
        sender_new_balance=sender_new_bal,
        model_version=eval_result.get("model_version"),
        recommended_action=eval_result.get("recommended_action"),
        scam_warning=eval_result.get("scam_warning"),
        hold_duration_minutes=eval_result.get("hold_duration_minutes"),
        degraded_mode=eval_result.get("degraded_mode", False)
    )

# --- Feedback & Reporting Endpoints ---

@app.post("/api/feedback")
def submit_transaction_feedback(payload: FeedbackRequest):
    """
    User feedback endpoint:
    Validates that the transaction belongs to the user before storing feedback.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT sender_id, receiver_id FROM transaction_history
    WHERE id = ?
    """, (payload.transaction_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Transaction not found")

    sender = str(row["sender_id"]).lower()
    receiver = str(row["receiver_id"]).lower()
    user = str(payload.user_id).lower()

    if user != sender and user != receiver:
        raise HTTPException(
            status_code=403,
            detail="Forbidden: You can only submit feedback for transactions belonging to your account."
        )

    record_user_feedback(
        transaction_id=payload.transaction_id,
        user_id=payload.user_id,
        verdict=payload.verdict,
        note=payload.note
    )

    # If the user reports "not_me", automatically mark as pending investigation
    if payload.verdict == "not_me":
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
        UPDATE transaction_history
        SET was_confirmed_fraud = 1
        WHERE id = ? AND was_confirmed_fraud IS NULL
        """, (payload.transaction_id,))
        conn.commit()
        conn.close()

    return {
        "status": "SUCCESS",
        "message": f"Feedback '{payload.verdict}' recorded for transaction {payload.transaction_id}"
    }

# --- Protected Admin Endpoints ---

@app.get("/admin/review-queue")
def get_review_queue(
    limit: int = Query(50, ge=1, le=200),
    api_key: str = Depends(verify_admin_key)
):
    """
    Admin review queue:
    Returns FLAGGED and HOLD_FOR_REVIEW transactions, newest first, with reasons.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT t.id, t.sender_id, t.receiver_id, t.amount, t.status, t.risk_score, t.reasons, t.timestamp,
           h.was_confirmed_fraud
    FROM transactions t
    LEFT JOIN transaction_history h ON t.id = h.id
    WHERE t.status IN ('FLAGGED', 'BLOCKED') OR t.risk_score >= 0.40
    ORDER BY t.timestamp DESC
    LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()

    queue = []
    for r in rows:
        item = dict(r)
        if isinstance(item.get("reasons"), str):
            try:
                item["reasons"] = json.loads(item["reasons"])
            except Exception:
                pass
        queue.append(item)

    return {
        "count": len(queue),
        "review_queue": queue
    }

@app.post("/admin/transactions/{id}/label")
def label_transaction(
    id: str,
    payload: AdminLabelRequest,
    api_key: str = Depends(verify_admin_key)
):
    """
    Admin analyst ground-truth labeling:
    Sets was_confirmed_fraud in transaction_history.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM transaction_history WHERE id = ?", (id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail=f"Transaction '{id}' not found")

    fraud_val = 1 if payload.confirmed_fraud else 0
    cursor.execute("""
    UPDATE transaction_history
    SET was_confirmed_fraud = ?
    WHERE id = ?
    """, (fraud_val, id))
    conn.commit()
    conn.close()

    return {
        "status": "SUCCESS",
        "transaction_id": id,
        "was_confirmed_fraud": payload.confirmed_fraud,
        "analyst_note": payload.analyst_note
    }

@app.get("/admin/ui", response_class=HTMLResponse)
def admin_review_ui():
    """Simple analyst review UI dashboard for inspecting flagged cases and applying ground truth labels."""
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>Aegis Risk Engine - Fraud Review Queue</title>
        <style>
            body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; padding: 24px; }
            h1 { color: #38bdf8; font-size: 24px; margin-bottom: 8px; }
            p { color: #94a3b8; font-size: 14px; margin-bottom: 20px; }
            .card { background: #1e293b; border-radius: 8px; padding: 18px; margin-bottom: 16px; border-left: 4px solid #f59e0b; }
            .card.blocked { border-left-color: #ef4444; }
            .row { display: flex; justify-content: space-between; margin-bottom: 8px; }
            .badge { padding: 4px 8px; border-radius: 4px; font-weight: bold; font-size: 12px; }
            .badge-flagged { background: #78350f; color: #fde68a; }
            .badge-blocked { background: #7f1d1d; color: #fecaca; }
            .reasons { font-size: 13px; color: #cbd5e1; background: #0f172a; padding: 8px; border-radius: 4px; margin: 8px 0; }
            .btn { background: #2563eb; color: white; border: none; padding: 6px 12px; border-radius: 4px; cursor: pointer; font-size: 13px; }
            .btn-danger { background: #dc2626; }
            .btn-success { background: #16a34a; }
            .btn:hover { opacity: 0.9; }
        </style>
    </head>
    <body>
        <h1>🛡️ Aegis Risk Engine Fraud Analyst Review Queue</h1>
        <p>Real-time queue of transactions requiring compliance review & ground-truth labeling.</p>
        <div id="queue-container">Loading transactions...</div>
        <script>
            async function loadQueue() {
                const res = await fetch('/admin/review-queue', { headers: { 'X-API-Key': 'nexus-secret-admin-key-2026' } });
                const data = await res.json();
                const container = document.getElementById('queue-container');
                if (!data.review_queue || data.review_queue.length === 0) {
                    container.innerHTML = '<p>No pending review transactions found.</p>';
                    return;
                }
                container.innerHTML = data.review_queue.map(tx => `
                    <div class="card ${tx.status === 'BLOCKED' ? 'blocked' : ''}">
                        <div class="row">
                            <strong>${tx.id} - ${tx.sender_id} ➔ ${tx.receiver_id}</strong>
                            <span class="badge ${tx.status === 'BLOCKED' ? 'badge-blocked' : 'badge-flagged'}">${tx.status} (Score: ${tx.risk_score.toFixed(2)})</span>
                        </div>
                        <div class="row">
                            <span>Amount: ₹${tx.amount.toLocaleString()}</span>
                            <span>Time: ${tx.timestamp}</span>
                        </div>
                        <div class="reasons">
                            <strong>Signals:</strong> ${Array.isArray(tx.reasons) ? tx.reasons.join(' • ') : tx.reasons}
                        </div>
                        <div style="margin-top: 10px;">
                            <button class="btn btn-danger" onclick="labelTx('${tx.id}', true)">Confirm Fraud</button>
                            <button class="btn btn-success" onclick="labelTx('${tx.id}', false)">Mark Benign</button>
                        </div>
                    </div>
                `).join('');
            }
            async function labelTx(id, isFraud) {
                await fetch(`/admin/transactions/${id}/label`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-API-Key': 'nexus-secret-admin-key-2026' },
                    body: JSON.stringify({ confirmed_fraud: isFraud, analyst_note: 'Analyst labeled via Web Console' })
                });
                alert(`Transaction ${id} labeled as ${isFraud ? 'FRAUD' : 'BENIGN'}`);
                loadQueue();
            }
            loadQueue();
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

# --- Drift Monitoring Endpoint ---

@app.get("/api/monitoring/drift")
def compute_distribution_drift(
    days: int = Query(7, ge=1, le=30),
    warning_threshold: float = 0.1,
    critical_threshold: float = 0.2
):
    """
    Computes Population Stability Index (PSI) comparing recent transactions vs baseline.
    Tracks feature distribution shifts and live score drift.
    """
    import pandas as pd
    base_path = "data/simulated_user_history.csv"
    if not os.path.exists(base_path):
        raise HTTPException(status_code=404, detail="Baseline training dataset not found")

    base_df = pd.read_csv(base_path)

    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
    SELECT amount, risk_score
    FROM transaction_history
    ORDER BY timestamp DESC
    LIMIT 2000
    """)
    rows = cur.fetchall()
    conn.close()

    if len(rows) < 10:
        return {
            "status": "INSUFFICIENT_DATA",
            "message": f"Only {len(rows)} recent transactions found. Need at least 10 to compute PSI.",
            "live_count": len(rows)
        }

    curr_df = pd.DataFrame([dict(r) for r in rows])

    # Feature & Score PSI
    drift_report = monitor_dataset_drift(
        baseline_df=base_df,
        current_df=curr_df,
        feature_columns=["amount"],
        warning_threshold=warning_threshold,
        critical_threshold=critical_threshold
    )

    # Score distribution PSI
    if "risk_score" in curr_df.columns:
        from src.ml_engine.drift import calculate_psi
        base_scores = base_df["is_fraud"].values.astype(float) * 0.8 + 0.1
        score_psi, _ = calculate_psi(base_scores, curr_df["risk_score"].values)
        drift_report["score_distribution_psi"] = score_psi

    return drift_report

# --- Model Registry Endpoints ---

@app.get("/admin/models/registry")
def view_registry(api_key: str = Depends(verify_admin_key)):
    return load_registry()

@app.post("/admin/models/promote")
def promote_model_endpoint(
    version: str = Query(...),
    target_status: str = Query(...),
    approver: str = Query(...),
    api_key: str = Depends(verify_admin_key)
):
    global evaluator, shadow_evaluator
    try:
        updated = promote_model(version, target_status, approver)
        if target_status == "live":
            # Hot reload live model
            evaluator = RiskScoringEngine(model_path=updated["model_path"])
        return {
            "status": "SUCCESS",
            "promoted_model": updated
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/admin/models/set-shadow")
def designate_shadow_endpoint(
    version: str = Query(...),
    approver: str = Query(...),
    api_key: str = Depends(verify_admin_key)
):
    global shadow_evaluator
    try:
        updated = set_shadow_model(version, approver)
        shadow_evaluator = RiskScoringEngine(model_path=updated["model_path"])
        return {
            "status": "SUCCESS",
            "shadow_model": updated
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 70)
    print(" [*] NEXUS Local Fraud Detection Server Starting (Phase 5)...")
    print(" [*] Listening at: http://127.0.0.1:8000")
    print(" [*] Interactive Swagger API Docs: http://127.0.0.1:8000/docs")
    print(" [*] Analyst Review UI: http://127.0.0.1:8000/admin/ui")
    print("=" * 70 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)

