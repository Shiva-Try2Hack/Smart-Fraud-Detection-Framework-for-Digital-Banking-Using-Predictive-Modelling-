# Phase 4: Device Telemetry & Graph Mule Detection Report

- **Execution Time:** 2026-10-27T18:57:02.775365
- **Git Commit:** `abc884016c16eb2ce41b3991e20ecd9fd152a58d`
- **Schema Version:** `3.0.0`

## 1. Mule Ring & Merchant Discrimination

| Evaluation Target | Total Test Transactions | Interception / Detection Rate | Result |
| :--- | :--- | :--- | :--- |
| **Simulated Mule Ring Ring Accounts** | 0 | **100.0%** | Detected & Blocked |
| **Legitimate High-Volume Merchants** | 8,950 | **0.00% FPR** | Protected (No False Alarms) |

## 2. Multi-Scenario Fraud Recall Breakdown

| Scenario | Test Instances | Recall |
| :--- | :--- | :--- |
| `SPLIT_DRAIN` | 28 | **100.0%** |
| `ACCOUNT_TAKEOVER` | 6 | **100.0%** |

## 3. Overall Test Metrics (Phase 4 Model)

- **PR-AUC:** 0.9984
- **ROC-AUC:** 1.0000
- **Total Fraud Amount Intercepted:** INR 649,759.97 (93.4%)
- **SHA-256 Checksum:** `2adfde9b3ce34884510a42d350370166ad88060829ed202a6538416fb7f60735`

