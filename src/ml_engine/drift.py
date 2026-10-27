"""
Population Stability Index (PSI) & Distribution Drift Monitoring for NEXUS Pay:
- Computes PSI for continuous and categorical features.
- Computes PSI for the model risk score distribution.
- Tracks feature-level distribution drift between baseline (training) and target (serving/recent window).
- Flags warnings when PSI > 0.1 (moderate shift) or PSI > 0.2 (significant distribution shift).
"""
import numpy as np
import pandas as pd
from typing import Dict, Any, List, Tuple

def calculate_psi(
    expected: np.ndarray,
    actual: np.ndarray,
    num_buckets: int = 10,
    epsilon: float = 1e-4
) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Calculate Population Stability Index (PSI) between baseline (expected) and target (actual).
    Formula: PSI = sum((Actual% - Expected%) * ln(Actual% / Expected%))
    """
    expected = np.asarray(expected, dtype=np.float64)
    actual = np.asarray(actual, dtype=np.float64)

    # Filter out NaNs / Infs
    expected = expected[np.isfinite(expected)]
    actual = actual[np.isfinite(actual)]

    if len(expected) == 0 or len(actual) == 0:
        return 0.0, []

    # If all values are identical or zero variance
    if np.all(expected == expected[0]) and np.all(actual == actual[0]):
        return 0.0, []

    # Generate quantile bin edges from expected baseline
    quantiles = np.linspace(0, 100, num_buckets + 1)
    bin_edges = np.percentile(expected, quantiles)
    bin_edges[0] = -np.inf
    bin_edges[-1] = np.inf
    # Make sure bin edges are strictly increasing
    bin_edges = np.unique(bin_edges)
    if len(bin_edges) < 2:
        return 0.0, []

    # Counts in each bin
    expected_counts, _ = np.histogram(expected, bins=bin_edges)
    actual_counts, _ = np.histogram(actual, bins=bin_edges)

    expected_pct = expected_counts / len(expected)
    actual_pct = actual_counts / len(actual)

    # Apply epsilon smoothing to prevent div by zero or log(0)
    expected_pct = np.clip(expected_pct, epsilon, 1.0)
    actual_pct = np.clip(actual_pct, epsilon, 1.0)

    # Normalize back to sum = 1
    expected_pct /= expected_pct.sum()
    actual_pct /= actual_pct.sum()

    bucket_psis = (actual_pct - expected_pct) * np.log(actual_pct / expected_pct)
    total_psi = float(np.sum(bucket_psis))

    bucket_details = []
    for i in range(len(bucket_psis)):
        bucket_details.append({
            "bucket_index": i,
            "expected_pct": float(round(expected_pct[i], 4)),
            "actual_pct": float(round(actual_pct[i], 4)),
            "psi": float(round(bucket_psis[i], 6))
        })

    return float(round(total_psi, 4)), bucket_details

def monitor_dataset_drift(
    baseline_df: pd.DataFrame,
    current_df: pd.DataFrame,
    feature_columns: List[str],
    warning_threshold: float = 0.1,
    critical_threshold: float = 0.2
) -> Dict[str, Any]:
    """
    Computes PSI across all specified feature columns and flags warnings.
    """
    results = {}
    high_drift_features = []
    moderate_drift_features = []

    for col in feature_columns:
        if col not in baseline_df.columns or col not in current_df.columns:
            continue
        exp_vals = baseline_df[col].dropna().values
        act_vals = current_df[col].dropna().values

        psi_val, details = calculate_psi(exp_vals, act_vals)
        status = "STABLE"
        if psi_val >= critical_threshold:
            status = "CRITICAL_DRIFT"
            high_drift_features.append(col)
        elif psi_val >= warning_threshold:
            status = "MODERATE_DRIFT"
            moderate_drift_features.append(col)

        results[col] = {
            "psi": psi_val,
            "status": status,
            "baseline_mean": float(np.mean(exp_vals)) if len(exp_vals) > 0 else 0.0,
            "current_mean": float(np.mean(act_vals)) if len(act_vals) > 0 else 0.0
        }

    return {
        "status": "CRITICAL" if high_drift_features else ("WARNING" if moderate_drift_features else "HEALTHY"),
        "features_checked": len(results),
        "high_drift_count": len(high_drift_features),
        "high_drift_features": high_drift_features,
        "moderate_drift_features": moderate_drift_features,
        "feature_metrics": results
    }
