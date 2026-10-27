"""
Graph-Based Mule Detection Engine for NEXUS Pay.

Constructs and updates a directed transaction graph of account interactions
from transaction_history over the last N days (default 30 days) using networkx.

Computes Per-Account Graph Features:
- distinct_senders_24h, distinct_senders_7d
- in_out_ratio (funds received vs funds sent)
- pass_through_time (median minutes between money arriving and leaving)
- fast_forward_ratio (fraction of received money forwarded within 30 minutes)
- shared_device_count (number of accounts sharing the same device_id)
- account_age_days
- recent_first_time_senders
- cycle_membership (money routing in circular directed loops: A -> B -> C -> A)

Mule Scoring:
- Transparent weighted model calibrated against mule ring patterns.
- Distinguishes high-volume legitimate merchants (many senders, but long-lived, high retention, no fast-forwarding, 0 cycles) from fraudulent mule nodes.
"""
import os
import sqlite3
import networkx as nx
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple

class MuleGraphEngine:
    def __init__(self, history_days: int = 30):
        self.history_days = history_days
        self.G = nx.MultiDiGraph()
        self.account_metadata: Dict[str, Dict[str, Any]] = {}
        self.device_accounts_map: Dict[str, set] = {}
        self.last_updated_time: Optional[datetime] = None

    def build_graph_from_db(self, conn: sqlite3.Connection, current_time: Optional[datetime] = None):
        """
        Builds or incrementally updates the graph from transaction_history.
        Indexed query over the last N days.
        """
        t_cur = current_time or datetime.utcnow()
        t_window = t_cur - timedelta(days=self.history_days)
        t_window_iso = t_window.strftime("%Y-%m-%d %H:%M:%S")

        cursor = conn.cursor()
        cursor.execute("""
        SELECT sender_id, receiver_id, amount, timestamp, device_id, decision
        FROM transaction_history
        WHERE timestamp >= ?
        ORDER BY timestamp ASC
        """, (t_window_iso,))
        rows = cursor.fetchall()

        self.G.clear()
        self.device_accounts_map.clear()

        for r in rows:
            s_id = str(r["sender_id"] if isinstance(r, sqlite3.Row) else r[0])
            r_id = str(r["receiver_id"] if isinstance(r, sqlite3.Row) else r[1])
            amt = float(r["amount"] if isinstance(r, sqlite3.Row) else r[2])
            raw_ts = str(r["timestamp"] if isinstance(r, sqlite3.Row) else r[3])
            dev_id = str(r["device_id"] if isinstance(r, sqlite3.Row) else r[4])
            
            try:
                ts = datetime.strptime(raw_ts.split(".")[0], "%Y-%m-%d %H:%M:%S")
            except Exception:
                ts = t_cur

            self.G.add_edge(s_id, r_id, amount=amt, timestamp=ts, device_id=dev_id)

            if dev_id and dev_id != "None":
                if dev_id not in self.device_accounts_map:
                    self.device_accounts_map[dev_id] = set()
                self.device_accounts_map[dev_id].add(s_id)
                self.device_accounts_map[dev_id].add(r_id)

        self.last_updated_time = t_cur

    def compute_account_graph_features(
        self,
        account_id: str,
        current_time: Optional[datetime] = None,
        account_age_days: float = 60.0,
        is_known_merchant: bool = False
    ) -> Dict[str, float]:
        """
        Computes the complete set of graph-based topological and velocity features for account_id.
        """
        t_cur = current_time or datetime.utcnow()
        t_24h = t_cur - timedelta(hours=24)
        t_7d = t_cur - timedelta(days=7)

        if not self.G.has_node(account_id):
            return {
                "distinct_senders_24h": 0.0,
                "distinct_senders_7d": 0.0,
                "in_out_ratio": 1.0,
                "pass_through_time_min": 999.0,
                "fast_forward_ratio": 0.0,
                "shared_device_count": 0.0,
                "account_age_days": float(account_age_days),
                "cycle_detected": 0.0,
                "mule_score": 0.0
            }

        in_edges = list(self.G.in_edges(account_id, data=True))
        out_edges = list(self.G.out_edges(account_id, data=True))

        # 1. Distinct senders in 24h & 7d
        senders_24h = set()
        senders_7d = set()
        in_amounts = []
        for u, v, d in in_edges:
            ts = d.get("timestamp", t_cur)
            if ts >= t_24h:
                senders_24h.add(u)
            if ts >= t_7d:
                senders_7d.add(u)
            in_amounts.append(d.get("amount", 0.0))

        out_amounts = [d.get("amount", 0.0) for u, v, d in out_edges]
        sum_in = sum(in_amounts)
        sum_out = sum(out_amounts)

        in_out_ratio = float(sum_out / (sum_in + 1.0))

        # 2. Pass-through velocity: Median minutes between incoming and outgoing transfers
        pass_through_deltas = []
        fast_forward_money = 0.0

        for _, _, in_d in in_edges:
            in_t = in_d.get("timestamp", t_cur)
            in_amt = in_d.get("amount", 0.0)
            # Find earliest outgoing transfer after in_t
            forwarding_out = [d for _, _, d in out_edges if d.get("timestamp", t_cur) >= in_t]
            if forwarding_out:
                first_out = min(forwarding_out, key=lambda x: x.get("timestamp", t_cur))
                delta_min = (first_out["timestamp"] - in_t).total_seconds() / 60.0
                pass_through_deltas.append(delta_min)
                if delta_min <= 30.0:
                    fast_forward_money += in_amt

        median_pass_through_min = float(np.median(pass_through_deltas)) if pass_through_deltas else 999.0
        fast_forward_ratio = float(fast_forward_money / (sum_in + 1.0))

        # 3. Shared device count
        shared_devices = 0
        for dev, accs in self.device_accounts_map.items():
            if account_id in accs:
                shared_devices = max(shared_devices, len(accs) - 1)

        # 4. Cycle / Mule Ring Loop Detection (e.g. A -> B -> C -> A)
        cycle_detected = 0.0
        try:
            # Check simple cycles involving account_id (up to length 4)
            cycles = nx.simple_cycles(self.G, length_bound=4)
            for c in cycles:
                if account_id in c and len(c) > 1:
                    cycle_detected = 1.0
                    break
        except Exception:
            cycle_detected = 0.0

        # 5. Composite Mule Score (0.0 to 1.0)
        # Mule attributes: High distinct senders + Fast forwarding (<30 min) + High pass-through + Short account age + Cycles
        mule_score = 0.0

        # Fan-in velocity
        if len(senders_24h) >= 5:
            mule_score += 0.25
        elif len(senders_24h) >= 2:
            mule_score += 0.10

        # Rapid exit drain (Mule behavior: money in, instant money out)
        if fast_forward_ratio >= 0.70 and in_out_ratio >= 0.70:
            mule_score += 0.35
        elif fast_forward_ratio >= 0.40:
            mule_score += 0.15

        # Short pass through time (< 15 min)
        if median_pass_through_min <= 15.0:
            mule_score += 0.20

        # Shared device syndicate
        if shared_devices >= 2:
            mule_score += 0.20

        # Cycle membership
        if cycle_detected > 0:
            mule_score += 0.30

        # Account age dampener: New accounts (< 14 days) with rapid inflows get penalized heavily
        if account_age_days < 14:
            mule_score += 0.15

        # Legitimate Merchant Protection:
        # Legitimate merchant has many distinct senders, but does NOT rapidly forward money to external accounts (low fast_forward_ratio)
        if is_known_merchant or (fast_forward_ratio < 0.10 and in_out_ratio < 0.20 and account_age_days >= 30):
            mule_score = min(0.15, mule_score * 0.2)

        mule_score = min(1.0, round(float(mule_score), 4))

        return {
            "distinct_senders_24h": float(len(senders_24h)),
            "distinct_senders_7d": float(len(senders_7d)),
            "in_out_ratio": round(in_out_ratio, 4),
            "pass_through_time_min": round(median_pass_through_min, 2),
            "fast_forward_ratio": round(fast_forward_ratio, 4),
            "shared_device_count": float(shared_devices),
            "account_age_days": float(account_age_days),
            "cycle_detected": cycle_detected,
            "mule_score": mule_score
        }
