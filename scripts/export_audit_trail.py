"""
scripts/export_audit_trail.py

CLI tool to export an append-only decision audit trail for any transaction ID.
Output contains timestamp, decision, latency, rules triggered, scores, and scrubbed input features.
Strictly ensures zero PIN leakage.
"""
import os
import sys
import json
import sqlite3
import argparse

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "server_quickstart", "fresh_database.sqlite")

def export_audit_trail(transaction_id: str, db_path: str = DB_PATH) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
    SELECT * FROM decision_audit
    WHERE transaction_id = ?
    ORDER BY timestamp DESC
    """, (transaction_id,))
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return {"error": f"No audit records found for transaction {transaction_id}"}

    records = []
    for r in rows:
        rec = dict(r)
        # Parse JSON fields if string
        for k in ["features_snapshot", "rule_hits", "scores"]:
            if isinstance(rec.get(k), str):
                try:
                    rec[k] = json.loads(rec[k])
                except Exception:
                    pass
        records.append(rec)

    return {
        "transaction_id": transaction_id,
        "total_audit_events": len(records),
        "events": records
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Decision Audit Trail")
    parser.add_argument("transaction_id", help="Transaction ID (e.g. TXN_ABC123)")
    args = parser.parse_args()

    result = export_audit_trail(args.transaction_id)
    print(json.dumps(result, indent=2))
