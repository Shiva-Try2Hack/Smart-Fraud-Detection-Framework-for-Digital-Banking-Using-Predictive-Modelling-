# Aegis Risk Engine — Smart Fraud Detection Framework (Aegis-3)

**Aegis Risk Engine** is an explainable, real-time fraud and anti-money-laundering (AML) detection framework for digital banking powered by the **Aegis-3** 5-layer scoring engine.

🌐 **Live Web Portal (GitHub Pages):** `https://shiva-try2hack.github.io/Smart-Fraud-Detection-Framework-for-Digital-Banking-Using-Predictive-Modelling-/`

---

## System Architecture (Anatomy)

```mermaid
flowchart LR
    A["1. Payment Simulator<br/>(simulator_ui.py)"] -->|TXN + PIN| B["2. Auth &amp; Session<br/>(PBKDF2 + PIN Check)"]
    B -->|Verified Payload| C["3. Aegis-3 Core<br/>(Layers A–E • 18ms)"]
    C <-->|200-TXN Window| D["4. SQLite &amp; Mule Graph<br/>(aegis_risk.db + NetworkX)"]
    C -->|6 Graded Actions| E["5. Decision Gate &amp; Portal<br/>(ALLOW → BLOCK + SHAP)"]
```

---

## How Aegis-3 Works

Every transaction is evaluated across **22 behavioral, graph, and session features** in ~18ms before money leaves the account:

```mermaid
flowchart TD
    IN["Incoming Payment"] --> LA["Layer A: User Spending DNA<br/>7d vs 30d shift, dormancy, 1m/1h/24h velocity"]
    LA --> LB["Layer B: Receiver &amp; AML Graph<br/>2-hop mule proximity, fan-in, round-tripping"]
    LB --> LC["Layer C: Session &amp; Specialists<br/>Remote access, scam pressure, structuring"]
    LC --> LD["Layer D: Calibrated Ensemble<br/>Rules + HistGradientBoosting + IsolationForest + Autoencoder"]
    LD --> LE["Layer E: Explainability<br/>Conformal p-value, disagreement meter, Top-4 SHAP reasons"]
    LE --> GATE{"Decision Gate"}
    GATE -->|"Risk &lt; 0.18"| ALLOW["ALLOW"]
    GATE -->|"0.18 – 0.35"| WARN["WARN_USER"]
    GATE -->|"0.35 – 0.52"| BIO["REQUIRE_BIOMETRIC"]
    GATE -->|"0.52 – 0.72"| OTP["REQUIRE_OTP"]
    GATE -->|"0.72 – 0.85"| HOLD["HOLD_REVIEW"]
    GATE -->|"Risk &ge; 0.85"| BLOCK["BLOCK"]
```

---

## Attack Scenarios Detected

| Scenario | Key Signals | Typical Gate Action |
|---|---|---|
| **Account Takeover (ATO)** | 5x+ spending spike, unfamiliar device, 1h velocity burst | `HOLD_REVIEW` / `BLOCK` |
| **Coerced Remote Scam** | Active screen-sharing / remote-desktop session + high balance depletion | `BLOCK` |
| **Structuring & Layering** | Repeated transfers just below the ₹50,000 new-payee threshold | `REQUIRE_OTP` |
| **Mule-Ring Syndicates** | 2-hop proximity to flagged mule accounts, fan-in funnels, cycles | `HOLD_REVIEW` |

---

## Repository Structure

- `index.html` — Standalone interactive Aegis Risk Engine web portal (deployed on GitHub Pages)
- `FINAL OUTCOME/aegis_model.py` — Aegis-3 5-layer fraud & AML scoring engine
- `FINAL OUTCOME/db.py` — SQLite persistence (`aegis_risk.db`) & PBKDF2-SHA256 auth
- `FINAL OUTCOME/simulator.py` & `FINAL OUTCOME/simulator_ui.py` — Desktop payment & attack simulator (Tkinter)
- `FINAL OUTCOME/evaluate_aegis.py` — Model evaluation & conformal calibration suite
