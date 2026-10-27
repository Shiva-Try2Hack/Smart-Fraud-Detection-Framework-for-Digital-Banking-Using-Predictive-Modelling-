"""
scripts/compare_shadow.py

Report script comparing live model vs shadow model performance:
- Disagreement rate between live model and shadow model.
- Evaluation of confirmed fraud caught by live vs shadow.
- Estimated difference in false blocks and flagged transactions.
"""
import os
import sys
import sqlite3
import pandas as pd
from typing import Dict, Any

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "server_quickstart", "fresh_database.sqlite")

def compare_shadow_live(db_path: str = DB_PATH) -> Dict[str, Any]:
    if not os.path.exists(db_path):
        return {"error": "Database not found"}

    conn = sqlite3.connect(db_path)
    query = """
    SELECT 
        s.transaction_id,
        s.live_model_version,
        s.live_decision,
        s.live_risk_score,
        s.shadow_model_version,
        s.shadow_decision,
        s.shadow_risk_score,
        s.is_disagreement,
        h.was_confirmed_fraud,
        h.amount
    FROM shadow_log s
    LEFT JOIN transaction_history h ON s.transaction_id = h.id
    ORDER BY s.timestamp DESC
    """
    try:
        df = pd.read_sql_query(query, conn)
    except Exception as e:
        conn.close()
        return {"error": str(e)}
    finally:
        conn.close()

    total_shadow_evals = len(df)
    if total_shadow_evals == 0:
        return {
            "total_evaluations": 0,
            "message": "No shadow evaluations recorded yet."
        }

    disagreements = df[df["is_disagreement"] == 1]
    disagreement_rate = len(disagreements) / total_shadow_evals

    live_blocks = (df["live_decision"] == "BLOCKED").sum()
    shadow_blocks = (df["shadow_decision"] == "BLOCKED").sum()

    live_flags = (df["live_decision"] == "FLAGGED").sum()
    shadow_flags = (df["shadow_decision"] == "FLAGGED").sum()

    confirmed_df = df[df["was_confirmed_fraud"].notnull()]
    confirmed_fraud = confirmed_df[confirmed_df["was_confirmed_fraud"] == 1]

    live_fraud_caught = (confirmed_fraud["live_decision"].isin(["FLAGGED", "BLOCKED"])).sum() if len(confirmed_fraud) > 0 else 0
    shadow_fraud_caught = (confirmed_fraud["shadow_decision"].isin(["FLAGGED", "BLOCKED"])).sum() if len(confirmed_fraud) > 0 else 0

    confirmed_legit = confirmed_df[confirmed_df["was_confirmed_fraud"] == 0]
    live_false_blocks = (confirmed_legit["live_decision"] == "BLOCKED").sum() if len(confirmed_legit) > 0 else 0
    shadow_false_blocks = (confirmed_legit["shadow_decision"] == "BLOCKED").sum() if len(confirmed_legit) > 0 else 0

    return {
        "total_evaluations": total_shadow_evals,
        "disagreement_count": len(disagreements),
        "disagreement_rate": round(disagreement_rate, 4),
        "live_model": df["live_model_version"].iloc[0] if total_shadow_evals > 0 else "N/A",
        "shadow_model": df["shadow_model_version"].iloc[0] if total_shadow_evals > 0 else "N/A",
        "live_blocks": int(live_blocks),
        "shadow_blocks": int(shadow_blocks),
        "live_flags": int(live_flags),
        "shadow_flags": int(shadow_flags),
        "confirmed_fraud_evaluations": len(confirmed_fraud),
        "live_confirmed_fraud_caught": int(live_fraud_caught),
        "shadow_confirmed_fraud_caught": int(shadow_fraud_caught),
        "confirmed_legit_evaluations": len(confirmed_legit),
        "live_false_blocks": int(live_false_blocks),
        "shadow_false_blocks": int(shadow_false_blocks),
        "delta_false_blocks": int(shadow_false_blocks - live_false_blocks)
    }

if __name__ == "__main__":
    report = compare_shadow_live()
    print("=" * 60)
    print("SHADOW VS LIVE MODEL PERFORMANCE COMPARISON REPORT")
    print("=" * 60)
    for k, v in report.items():
        print(f"  {k:35}: {v}")
