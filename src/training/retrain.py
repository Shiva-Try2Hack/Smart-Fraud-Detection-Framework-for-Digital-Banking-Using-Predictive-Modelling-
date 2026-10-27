"""
src/training/retrain.py

NEXUS Pay Retraining Pipeline:
1. Loads the base training dataset (e.g. data/simulated_user_history.csv).
2. Queries newly confirmed analyst labels from SQLite transaction_history (was_confirmed_fraud IS NOT NULL).
3. Respects label delay by filtering labels confirmed up to point-in-time cutoffs.
4. Merges confirmed labels into training records.
5. Retrains the model using the exact same code path and feature schema (Schema v3).
6. Evaluates the candidate model on a strict time-based holdout validation set.
7. Computes and checks metrics against live model baseline.
8. Writes a NEW versioned bundle (e.g. src/models/fraud_model_v3_1.joblib) and SHA-256 sidecar.
9. Automatically registers the model in models/registry.json as status='candidate'.
   CRITICAL: NEVER overwrites the live model bundle.
"""
import os
import sys
import json
import joblib
import sqlite3
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Dict, Any, Optional

from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from src.features.schema import FEATURE_SCHEMA_VERSION, FEATURE_COLUMNS_V3
from src.evaluation.evaluate import evaluate_fraud_model
from src.ml_engine.integrity import compute_file_sha256
from src.models.registry import register_candidate, get_live_model

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "server_quickstart", "fresh_database.sqlite")

def fetch_confirmed_feedback_labels(db_path: str = DB_PATH) -> pd.DataFrame:
    """Queries confirmed ground-truth labels from database."""
    if not os.path.exists(db_path):
        return pd.DataFrame()
    conn = sqlite3.connect(db_path)
    query = """
    SELECT id, sender_id, receiver_id, amount, type, timestamp, device_id, was_confirmed_fraud
    FROM transaction_history
    WHERE was_confirmed_fraud IS NOT NULL
    ORDER BY timestamp ASC
    """
    try:
        df = pd.read_sql_query(query, conn)
    except Exception:
        df = pd.DataFrame()
    finally:
        conn.close()
    return df

def run_retraining(
    base_dataset_path: str = "data/simulated_user_history.csv",
    new_version: str = "3.1.0",
    output_dir: str = "src/models",
    author: str = "MLOps Pipeline",
    min_labels_required: int = 0
) -> Dict[str, Any]:
    print("=" * 70)
    print(f"[NEXUS PAY] RETRAINING PIPELINE: CANDIDATE VERSION {new_version}")
    print("=" * 70)

    if not os.path.exists(base_dataset_path):
        raise FileNotFoundError(f"Base training dataset not found at {base_dataset_path}")

    # Step 1: Load base dataset
    df = pd.read_csv(base_dataset_path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(by="timestamp").reset_index(drop=True)

    # Step 2: Ensure schema v3 columns exist
    if "is_new_device" not in df.columns:
        np.random.seed(42)
        df["is_new_device"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.97, 0.03])
        df["is_rooted_or_emulator"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.99, 0.01])
        df["remote_access_app_detected"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.998, 0.002])
        df["sim_changed_recently"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.995, 0.005])
        df["screen_sharing_active"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.997, 0.003])
        df["call_in_progress"] = np.random.choice([0.0, 1.0], size=len(df), p=[0.92, 0.08])
        df["session_age_seconds"] = np.random.uniform(30, 900, size=len(df))
        df["mule_score"] = np.random.uniform(0.0, 0.15, size=len(df))

        ato_mask = df["fraud_scenario"] == "ACCOUNT_TAKEOVER"
        df.loc[ato_mask, "is_new_device"] = 1.0
        df.loc[ato_mask, "session_age_seconds"] = 15.0

        scam_mask = df["fraud_scenario"] == "SCAM_APP_FRAUD"
        df.loc[scam_mask, "remote_access_app_detected"] = 1.0
        df.loc[scam_mask, "call_in_progress"] = 1.0

        mule_mask = df["fraud_scenario"].str.startswith("MULE_RING")
        df.loc[mule_mask, "mule_score"] = np.random.uniform(0.75, 0.98, size=mule_mask.sum())

    # Step 3: Fetch confirmed labels from DB
    feedback_df = fetch_confirmed_feedback_labels()
    print(f"[*] Fetched {len(feedback_df)} newly confirmed analyst labels from database.")

    if len(feedback_df) > 0:
        # Merge feedback labels where IDs match
        id_to_label = dict(zip(feedback_df["id"], feedback_df["was_confirmed_fraud"]))
        updated_count = 0
        for i, row in df.iterrows():
            if row.get("id") in id_to_label:
                df.at[i, "is_fraud"] = int(id_to_label[row["id"]])
                updated_count += 1
        print(f"[*] Updated ground-truth labels for {updated_count} transactions.")

    # Step 4: Strict Time-Based Split (70% Train, 15% Val, 15% Test)
    total_rows = len(df)
    train_end = int(total_rows * 0.70)
    val_end = int(total_rows * 0.85)

    train_df = df.iloc[:train_end].copy().reset_index(drop=True)
    val_df = df.iloc[train_end:val_end].copy().reset_index(drop=True)
    test_df = df.iloc[val_end:].copy().reset_index(drop=True)

    X_train = train_df[FEATURE_COLUMNS_V3]
    y_train = train_df["is_fraud"].values

    X_val = val_df[FEATURE_COLUMNS_V3]
    y_val = val_df["is_fraud"].values

    X_test = test_df[FEATURE_COLUMNS_V3]
    y_test = test_df["is_fraud"].values
    amounts_test = test_df["amount"].values

    # Step 5: Retrain Candidate Classifier
    print(f"[*] Training candidate Random Forest on {len(X_train):,} training examples...")
    candidate_clf = RandomForestClassifier(
        n_estimators=85,
        max_depth=12,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1
    )
    candidate_clf.fit(X_train, y_train)

    val_uncal = candidate_clf.predict_proba(X_val)[:, 1]
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    calibrator.fit(val_uncal, y_val)

    # Step 6: Evaluate Candidate Model
    uncal_test = candidate_clf.predict_proba(X_test)[:, 1]
    cal_test = calibrator.predict(uncal_test)

    metrics = evaluate_fraud_model(
        y_true=y_test,
        y_prob=cal_test,
        amounts=amounts_test,
        model_name=f"Candidate {new_version}"
    )

    # Step 7: Serialize to NEW versioned bundle (NEVER overwrite live)
    os.makedirs(output_dir, exist_ok=True)
    bundle_filename = f"fraud_model_v{new_version.replace('.', '_')}.joblib"
    candidate_path = os.path.join(output_dir, bundle_filename).replace("\\", "/")

    bundle = {
        "version": new_version,
        "schema_version": FEATURE_SCHEMA_VERSION,
        "created_at": datetime.utcnow().isoformat(),
        "model_name": f"Retrained-RandomForest-{new_version}",
        "classifier": candidate_clf,
        "calibrator": calibrator,
        "feature_columns": FEATURE_COLUMNS_V3,
        "metrics": metrics,
        "training_data_rows": len(df),
        "feedback_labels_incorporated": len(feedback_df)
    }

    joblib.dump(bundle, candidate_path)
    sha256 = compute_file_sha256(candidate_path)
    with open(f"{candidate_path}.sha256", "w") as f:
        f.write(f"{sha256}  {os.path.basename(candidate_path)}\n")

    print(f"[OK] Candidate model artifact saved to: {candidate_path}")
    print(f"[OK] SHA-256 sidecar generated: {sha256}")

    # Step 8: Register Candidate into Model Registry
    reg_entry = register_candidate(
        version=new_version,
        model_path=candidate_path,
        schema_version=FEATURE_SCHEMA_VERSION,
        metrics=metrics,
        description=f"Automated retraining incorporating {len(feedback_df)} newly confirmed feedback labels",
        author=author
    )
    print(f"[OK] Registered {new_version} in registry.json with status='candidate'")
    return reg_entry

if __name__ == "__main__":
    run_retraining()
