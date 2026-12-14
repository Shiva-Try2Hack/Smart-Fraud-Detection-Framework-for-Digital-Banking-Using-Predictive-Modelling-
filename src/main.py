import uuid
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel, Field
from typing import Optional, List

from src.ml_engine.evaluator import RiskScoringEngine
from src.db.database import (
    log_transaction,
    get_recent_transactions,
    get_dashboard_metrics,
    get_account,
    list_all_accounts,
    adjust_balance
)

app = FastAPI(
    title="Aegis Risk Engine — Fraud Detection & Surveillance Server API",
    description="Aegis Risk Engine Backend Scoring Engine & Digital Banking Surveillance API",
    version="2.3.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = RiskScoringEngine()

class PaymentRequest(BaseModel):
    sender_id: str = Field(..., example="shiva@okaxis")
    receiver_id: str = Field(..., example="prasad@oksbi")
    transaction_type: Optional[str] = Field("TRANSFER", example="TRANSFER")
    type: Optional[str] = Field(None, example="UPI")
    amount: float = Field(..., gt=0, example=5000.0)
    pin: Optional[str] = Field("1234", example="1234")
    note: Optional[str] = Field(None, example="Dinner")
    timestamp: Optional[str] = Field(None, example="2026-10-05 03:30:00")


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
    receiver_new_balance: Optional[float] = None
    timestamp: str

@app.get("/")
def health_check():
    return {
        "service": "Nexus Pay FDS Server API",
        "status": "online",
        "version": "2.4.0"
    }

@app.post("/api/auth/login")
def auth_login(payload: dict):
    identifier = payload.get("email") or payload.get("login") or payload.get("username", "")
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=401, detail="Account not found with provided credentials")
    
    # Return user session
    return {
        "status": "SUCCESS",
        "access_token": f"jwt-{uuid.uuid4().hex}",
        "user": acc
    }

@app.post("/api/auth/register")
def auth_register(payload: dict):
    full_name = payload.get("full_name", "").strip()
    email = payload.get("email", "").strip()
    pin = payload.get("pin", "1234").strip()
    
    if not full_name or not email:
        raise HTTPException(status_code=400, detail="Full name and email are required")
        
    username = email.split("@")[0].lower()
    upi_id = f"{username}@okaxis"
    
    from src.db.database import create_or_update_account
    create_or_update_account(
        username=username,
        full_name=full_name,
        upi_id=upi_id,
        pin=pin,
        initial_balance=25000.0,
        is_evil=0
    )
    acc = get_account(username)
    return {
        "status": "SUCCESS",
        "access_token": f"jwt-{uuid.uuid4().hex}",
        "user": acc
    }

@app.post("/api/auth/verify-pin")
def auth_verify_pin(payload: dict):
    identifier = payload.get("upi_id") or payload.get("identifier", "")
    pin = str(payload.get("pin", "")).strip()
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
        
    if str(acc.get("pin", "")).strip() != pin:
        raise HTTPException(status_code=400, detail="Incorrect 4-digit UPI PIN")
        
    return {
        "status": "SUCCESS",
        "verified": True,
        "valid": True,
        "balance": acc.get("balance", 0.0)
    }

@app.get("/api/accounts")
def get_accounts():
    return list_all_accounts()

@app.get("/api/accounts/{identifier}")
def get_single_account(identifier: str):
    acc = get_account(identifier)
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    return acc

@app.get("/api/accounts/{identifier}/transactions")
def get_user_transactions(identifier: str, limit: int = 100):
    txns = get_recent_transactions(limit=limit)
    clean_id = identifier.lower().strip()
    filtered = [
        t for t in txns
        if clean_id in str(t.get("sender_id", "")).lower() or clean_id in str(t.get("receiver_id", "")).lower()
    ]
    return filtered

@app.post("/api/accounts/{identifier}/profile-image")
def update_profile_image(identifier: str, payload: dict):
    return {"status": "SUCCESS", "message": "Profile image updated"}

@app.put("/api/accounts/{identifier}/card")
def update_virtual_card(identifier: str, payload: dict):
    return {"status": "SUCCESS", "message": "Card updated"}

@app.post("/api/feedback")
def submit_feedback(payload: dict):
    return {"status": "SUCCESS", "message": "Feedback recorded"}

@app.post("/api/payment/process", response_model=PaymentResponse)
def process_payment(payload: PaymentRequest):
    sender_acc = get_account(payload.sender_id)
    receiver_acc = get_account(payload.receiver_id)

    sender_bal = sender_acc["balance"] if sender_acc else 50000.0
    receiver_bal = receiver_acc["balance"] if receiver_acc else 0.0

    eval_dict = {
        "sender_id": payload.sender_id,
        "receiver_id": payload.receiver_id,
        "transaction_type": payload.transaction_type,
        "amount": payload.amount,
        "sender_current_balance": sender_bal,
        "receiver_current_balance": receiver_bal
    }

    eval_result = engine.evaluate_transaction(eval_dict)

    # 1. PIN verification
    if sender_acc and payload.pin and str(sender_acc["pin"]).strip() != str(payload.pin).strip():
        eval_result["status"] = "BLOCKED"
        eval_result["risk_level"] = "CRITICAL"
        eval_result["risk_score"] = 1.0
        eval_result["reasons"].append(f"Security Alert: Incorrect UPI PIN supplied for account {payload.sender_id}")

    # 2. Blacklist check (Evil / mule accounts)
    if receiver_acc and receiver_acc.get("is_evil") == 1:
        eval_result["status"] = "BLOCKED"
        eval_result["risk_level"] = "CRITICAL"
        eval_result["risk_score"] = 1.0
        eval_result["reasons"].append(f"Blacklist Trigger: Recipient {payload.receiver_id} is a known flagged syndicate/mule node")

    txn_id = f"TXN_{uuid.uuid4().hex[:10].upper()}"
    txn_time = payload.timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    sender_new_bal = sender_bal
    receiver_new_bal = receiver_bal

    # If APPROVED, update balances in DB
    if eval_result["status"] == "APPROVED":
        if sender_acc:
            _, sender_new_bal = adjust_balance(payload.sender_id, -payload.amount)
        if receiver_acc:
            _, receiver_new_bal = adjust_balance(payload.receiver_id, payload.amount)

    log_record = {
        "id": txn_id,
        "sender_id": payload.sender_id,
        "receiver_id": payload.receiver_id,
        "transaction_type": payload.transaction_type,
        "amount": payload.amount,
        "sender_current_balance": sender_bal,
        "receiver_current_balance": receiver_bal,
        "status": eval_result["status"],
        "risk_score": eval_result["risk_score"],
        "risk_level": eval_result["risk_level"],
        "reasons": eval_result["reasons"],
        "timestamp": txn_time
    }
    log_transaction(log_record)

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
        sender_new_balance=sender_new_bal if eval_result["status"] == "APPROVED" else sender_bal,
        receiver_new_balance=receiver_new_bal if eval_result["status"] == "APPROVED" else receiver_bal,
        timestamp=txn_time
    )

@app.get("/api/admin/transactions")
def fetch_transactions(
    limit: int = Query(50, ge=1, le=500),
    status: Optional[str] = Query(None)
):
    return get_recent_transactions(limit=limit, status_filter=status)

@app.get("/api/admin/stats")
def fetch_stats():
    return get_dashboard_metrics()

@app.get("/admin/review-queue")
def get_review_queue(limit: int = 50):
    txns = get_recent_transactions(limit=limit)
    queue = [t for t in txns if t.get("status") in ["FLAGGED", "BLOCKED"] or float(t.get("risk_score", 0.0)) >= 0.4]
    return {
        "count": len(queue),
        "review_queue": queue
    }

@app.get("/admin/ui", response_class=HTMLResponse)
def admin_review_ui():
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
        </style>
    </head>
    <body>
        <h1>🛡️ Aegis Risk Engine Fraud Analyst Review Queue</h1>
        <p>Real-time queue of transactions requiring compliance review & ground-truth inspection.</p>
        <div id="queue-container">Loading transactions...</div>
        <script>
            async function loadQueue() {
                try {
                    const res = await fetch('/admin/review-queue');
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
                                <span class="badge ${tx.status === 'BLOCKED' ? 'badge-blocked' : 'badge-flagged'}">${tx.status} (Score: ${Number(tx.risk_score).toFixed(2)})</span>
                            </div>
                            <div class="row">
                                <span>Amount: ₹${Number(tx.amount).toLocaleString()}</span>
                                <span>Time: ${tx.created_at || tx.timestamp || 'Recent'}</span>
                            </div>
                            <div class="reasons">
                                <strong>Signals:</strong> ${Array.isArray(tx.reasons) ? tx.reasons.join(' • ') : tx.reasons}
                            </div>
                        </div>
                    `).join('');
                } catch(e) {
                    document.getElementById('queue-container').innerHTML = '<p>Failed to load review queue: ' + e.message + '</p>';
                }
            }
            loadQueue();
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


