# 📋 Changelog — Aegis Risk Engine & Fraud Detection Framework

All notable changes to the **Aegis Risk Engine Client App & Fraud Detection Framework** are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v3.0.0-rc1] — 2026-10-27 (Aegis Risk Engine Framework Rebuild)

### 🚀 Phase 1: Honest Evaluation & Model Rebuild
- Established strict time-based split on `step` (70% train, 15% val, 15% test) eliminating future data leakage.
- Removed target-leaking balance error columns (`newbalanceOrig`, `orig_balance_err`, `dest_balance_err`).
- Cryptographic SHA-256 sidecar hashes (`fraud_model.pkl.sha256`) verified before loading model artifacts.
- Integrated SHAP `TreeExplainer` for transaction explanation reason codes.

### 👥 Phase 2: User Behavioral History & Velocity Features
- Added `transaction_history` and `pin_attempts` indexed tables.
- Implemented point-in-time behavioral service computing 30-day z-scores, percentiles, and multi-window velocity counters (`1min`, `1h`, `24h`).
- Built multi-scenario realistic financial simulation (`src/simulation/generate_dataset.py`) synthesizing 182,030 events across 2,000 user profiles.
- Retrained behavioral Random Forest model bundle (`fraud_model_v2.joblib`).

### ⚖️ Phase 3: Cost-Based Multi-Layer Decision Layer
- Replaced rigid hardcoded drain rules with graded 70%, 85%, and 95% balance depletion limits.
- Introduced ₹50,000 daily limit for recipients added in the last 24 hours.
- Cost-based threshold optimization (`config/decision_config.yaml`) reducing expected cost by 51.9%.
- Additive risk tier actions: `ALLOW`, `WARN_USER`, `REQUIRE_BIOMETRIC`, `REQUIRE_OTP`, `HOLD_FOR_REVIEW`, `BLOCK`.

### 📱 Phase 4: Device/Session Telemetry & Graph Mule Detection
- Extended `PaymentRequest` with 11 optional, privacy-first device and session signals.
- Implemented pseudonymous per-install `device_id` and declared package visibility in Android client.
- Built directed graph engine (`networkx`) tracking pass-through forwarding, cycles, and mule scores.
- Achieved 100% mule ring detection while ensuring 0.00% false positives on popular merchants.

### 🔄 Phase 5: Feedback Loops, Retraining, Shadow Mode, Audit & Monitoring
- Added `POST /api/feedback` with strict user ownership validation (HTTP 403 on third-party attempts).
- Protected admin queue (`/admin/review-queue`, `/admin/transactions/{id}/label`) with web review UI (`/admin/ui`).
- Automated retraining pipeline (`src/training/retrain.py`) creating versioned candidate bundles without overwriting live models.
- Model registry (`models/registry.json`) tracking candidate $\to$ shadow $\to$ live lifecycle with required approval names.
- Shadow mode silently scoring live traffic with performance reports (`scripts/compare_shadow.py`).
- Population Stability Index (PSI) drift monitoring and append-only decision audit logging.
- Passwords and PINs hashed with `bcrypt` (10 rounds) and protected against brute-force lockout.

### 🛡️ Phase 6: Adversarial Red-Team Penetration Testing
- Created `src/attack_tests/` with 10 simulated penetration scenarios.
- Measured honest detection rates, leakage figures, and weakest spots (split-drain, mimicry).
- Added regression test suite (`tests/test_phase_6.py`) locking in defense behaviors.

### 📚 Phase 7: Honest Documentation, Model Card, Threat Model & CI
- Rewrote `README.md` removing unsupported marketing claims and replacing them with empirical benchmarks.
- Published `docs/MODEL_CARD.md`, `docs/API.md`, and `docs/SECURITY.md`.
- Automated GitHub Actions CI workflow running `ruff` linting, unit tests, and smoke evaluations.

---

## [v2.4.0] — 2026-10-26 (Nexus Pay Mobile Client & Cloud Guard)

### 🌟 Added
- **Native Android Client (`app/`)**: Full-featured Jetpack Compose mobile banking application with Material 3 styling, Apple-style liquid glass aesthetics, and dark/light dynamic theme switching.
- **Client-Side Testing Environment**: Anyone can install the APK or clone the Android project in Android Studio to test live fraud interception against our high-accuracy machine learning model.
- **Dual-Engine Predictive ML Model Artifact (`src/models/fraud_model.pkl`)**:
  - Supervised Random Forest Classifier trained on PaySim transaction distribution with tuned decision boundaries.
  - Unsupervised Isolation Forest for zero-day behavioral and statistical anomaly detection.
  - Sub-15ms inference latency.
- **Interactive 3D Virtual EMV Card**:
  - 3D card flip animation (`graphicsLayer(rotationY)`).
  - Front: 16-digit embossed number, cardholder name, expiry date, golden EMV chip.
  - Back: Magnetic stripe, signature strip, tap-to-reveal 3-digit CVV.
- **Tactile Security Gate**:
  - Masked bank balance by default (`••••••••`).
  - Tactile frosted numeric PIN keypad with server verification.
  - Biometric lock and vibration haptic feedback.
- **NFC Tap-to-Pay**:
  - Hardware NFC presence detection with host card emulation (HCE) token preparation.
  - QR Scanner with ML Kit and CameraX integration.
- **Automated GitHub Actions CI/CD (`.github/workflows/build_android_apk.yml`)**:
  - Automates Gradle assembleDebug builds on Ubuntu runners.
  - Generates downloadable APK artifacts and auto-publishes releases on version tags.

### 🔒 Security & Architecture Refinements
- **Protected Server Runtime Separation**: Completely decoupled private host-side server runners (`server_ui.py`, `run_server.py`, `admin_monitor.py`, `database.sqlite`) from public distribution.
- **Zero Sensitive Data Leaks**: Sanitized credentials, tokens, local development `.env`, keystore passwords, and personal machine paths.
- **Decoupled Gateway Protocol**: The mobile app seamlessly connects to the managed fraud scoring server gateway without requiring local port forwarding or static IP exposures.

---

## [v2.3.0] — 2026-10-18 (NEXUS FDS Core Release)

### 🌟 Added
- Multi-tier detection pipeline: Deterministic Heuristic Engine + Contextual Behavioral Feature Engine + Dual ML Models.
- NumPy-optimized inference vectors eliminating PyArrow runtime overhead.
- Pre-configured legitimate user accounts and blacklisted syndicate mule nodes for live scenario testing.
- Windows desktop administrative management GUI with real-time surveillance feed.

---

## [v2.2.0] — 2026-10-08 (Initial Model & Engine Framework)

### 🌟 Added
- Core transaction fraud scoring pipeline.
- Supervised ML model trained on PaySim synthetic financial dataset.
- FastAPI REST endpoints for real-time transaction processing.
