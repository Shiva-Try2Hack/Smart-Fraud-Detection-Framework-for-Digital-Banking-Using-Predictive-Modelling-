"""Aegis Risk Engine — Desktop Payment Simulator UI (Tkinter + Aegis-1)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from db import get_account, init_db, list_accounts, update_balance
from simulator import PRESETS, simulate_payment


class SimulatorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Aegis Risk Engine — Payment Simulator (Aegis-2)")
        self.geometry("760x620")
        self.resizable(False, False)

        init_db()
        self.accounts = list_accounts()
        self.account_names = [a["account_id"] for a in self.accounts]

        self._build_ui()
        self._on_sender_change()

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 5}

        # Account & Auth Frame
        auth_frame = ttk.LabelFrame(self, text="1. Sender Account & Authentication")
        auth_frame.pack(fill="x", padx=12, pady=8)

        ttk.Label(auth_frame, text="Sender:").grid(row=0, column=0, sticky="w", **pad)
        self.sender_var = tk.StringVar(value=self.account_names[0])
        self.sender_cb = ttk.Combobox(auth_frame, textvariable=self.sender_var, values=self.account_names, state="readonly", width=20)
        self.sender_cb.grid(row=0, column=1, **pad)
        self.sender_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_sender_change())

        self.balance_lbl = ttk.Label(auth_frame, text="Balance: INR 0.00")
        self.balance_lbl.grid(row=0, column=2, columnspan=2, sticky="w", **pad)

        ttk.Label(auth_frame, text="Password:").grid(row=1, column=0, sticky="w", **pad)
        self.password_var = tk.StringVar()
        ttk.Entry(auth_frame, textvariable=self.password_var, show="*", width=22).grid(row=1, column=1, **pad)

        ttk.Label(auth_frame, text="Payment PIN:").grid(row=1, column=2, sticky="w", **pad)
        self.pin_var = tk.StringVar()
        ttk.Entry(auth_frame, textvariable=self.pin_var, show="*", width=12).grid(row=1, column=3, **pad)

        # Payment & Scenario Frame
        pay_frame = ttk.LabelFrame(self, text="2. Payment Details & Fraud Scenario")
        pay_frame.pack(fill="x", padx=12, pady=8)

        ttk.Label(pay_frame, text="Receiver:").grid(row=0, column=0, sticky="w", **pad)
        self.receiver_var = tk.StringVar(value="Vikram_Mule" if "Vikram_Mule" in self.account_names else self.account_names[-1])
        ttk.Combobox(pay_frame, textvariable=self.receiver_var, values=self.account_names, state="readonly", width=20).grid(row=0, column=1, **pad)

        ttk.Label(pay_frame, text="Amount (INR):").grid(row=0, column=2, sticky="w", **pad)
        self.amount_var = tk.StringVar(value="2500")
        ttk.Entry(pay_frame, textvariable=self.amount_var, width=14).grid(row=0, column=3, **pad)

        ttk.Label(pay_frame, text="Scenario Preset:").grid(row=1, column=0, sticky="w", **pad)
        self.scenario_var = tk.StringVar(value="normal")
        sc_cb = ttk.Combobox(
            pay_frame,
            textvariable=self.scenario_var,
            values=["normal", "ato", "coerced_scam", "structuring", "mule_ring", "custom"],
            state="readonly",
            width=20,
        )
        sc_cb.grid(row=1, column=1, **pad)
        sc_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_preset())

        # Flags
        self.new_payee_var = tk.IntVar(value=0)
        self.remote_var = tk.IntVar(value=0)
        self.ip_mis_var = tk.IntVar(value=0)
        self.dev_new_var = tk.IntVar(value=0)
        self.struct_var = tk.IntVar(value=0)

        flags_frame = ttk.Frame(pay_frame)
        flags_frame.grid(row=2, column=0, columnspan=4, sticky="w", padx=10, pady=6)
        ttk.Checkbutton(flags_frame, text="New Payee", variable=self.new_payee_var).pack(side="left", padx=6)
        ttk.Checkbutton(flags_frame, text="Remote Access", variable=self.remote_var).pack(side="left", padx=6)
        ttk.Checkbutton(flags_frame, text="IP/ASN Mismatch", variable=self.ip_mis_var).pack(side="left", padx=6)
        ttk.Checkbutton(flags_frame, text="New Device", variable=self.dev_new_var).pack(side="left", padx=6)
        ttk.Checkbutton(flags_frame, text="Structuring", variable=self.struct_var).pack(side="left", padx=6)

        ttk.Button(self, text="Simulate Payment with Aegis-2", command=self._submit).pack(pady=8)

        # Output Frame
        out_frame = ttk.LabelFrame(self, text="3. Aegis-2 Verification Output (Saved to Web Portal)")
        out_frame.pack(fill="both", expand=True, padx=12, pady=8)

        self.output = tk.Text(out_frame, height=14, wrap="word", font=("Consolas", 10))
        self.output.pack(fill="both", expand=True, padx=8, pady=8)

    def _on_sender_change(self) -> None:
        acc = get_account(self.sender_var.get())
        if acc:
            self.balance_lbl.config(text=f"Balance: INR {acc['balance']:,.2f} ({acc['role']})")
            self.password_var.set(acc["password"])
            self.pin_var.set(acc["pin"])

    def _apply_preset(self) -> None:
        sc = self.scenario_var.get()
        if sc in PRESETS:
            p = PRESETS[sc]
            self.amount_var.set(str(int(p["amount"])))
            self.new_payee_var.set(int(p["is_new_payee"]))
            self.remote_var.set(int(p["remote_access_flag"]))
            self.ip_mis_var.set(int(p["ip_asn_mismatch"]))
            self.dev_new_var.set(int(p["device_fingerprint_new"]))
            self.struct_var.set(int(p["is_structuring"]))

    def _submit(self) -> None:
        sender_id = self.sender_var.get()
        receiver_id = self.receiver_var.get()
        if sender_id == receiver_id:
            messagebox.showerror("Invalid", "Sender and receiver cannot be the same.")
            return

        acc = get_account(sender_id)
        if not acc:
            messagebox.showerror("Error", "Sender account not found.")
            return

        if self.password_var.get() != acc["password"]:
            messagebox.showerror("Auth Failed", "Incorrect account password.")
            return
        if self.pin_var.get() != acc["pin"]:
            messagebox.showerror("Auth Failed", "Incorrect payment PIN.")
            return

        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("Invalid Amount", "Enter a valid numeric amount.")
            return

        sc = self.scenario_var.get()
        base = dict(PRESETS.get(sc, PRESETS["normal"]))
        base.update(
            {
                "sender_id": sender_id,
                "receiver_id": receiver_id,
                "amount": amount,
                "sender_balance": acc["balance"],
                "is_new_payee": self.new_payee_var.get(),
                "remote_access_flag": self.remote_var.get(),
                "ip_asn_mismatch": self.ip_mis_var.get(),
                "device_fingerprint_new": self.dev_new_var.get(),
                "is_structuring": self.struct_var.get(),
            }
        )

        rec = simulate_payment(base, scenario=sc)
        if rec["decision"] == "ALLOW" and acc["balance"] >= amount:
            update_balance(sender_id, acc["balance"] - amount)
            self._on_sender_change()

        self.output.delete("1.0", tk.END)
        lines = [
            f"Transaction ID : {rec['txn_id']}",
            f"Route          : {rec['sender_id']} -> {rec['receiver_id']}",
            f"Amount         : INR {rec['amount']:,.2f}",
            f"Decision       : {rec['decision']}  (Risk Score: {rec['risk_score']:.4f})",
            f"Model          : {rec['model_name']} v{rec['model_version']}",
            f"Rules Triggered: {', '.join(rec['rule_triggers']) if rec['rule_triggers'] else 'None'}",
            "",
            "SHAP Reason Codes:",
        ]
        for r in rec["reason_codes"]:
            lines.append(f"  - {r['label']} (value={r['value']}, impact={r['impact']:+.4f})")
        lines.append("\nSaved to nexus_final.db — refresh http://127.0.0.1:8080 to view & report.")
        self.output.insert("1.0", "\n".join(lines))


if __name__ == "__main__":
    app = SimulatorApp()
    app.mainloop()

