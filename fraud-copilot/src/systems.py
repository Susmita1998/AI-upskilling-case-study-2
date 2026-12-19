"""Synthetic internal systems (alert queue, transaction DB, device DB, merchant DB).

These stand in for the real systems. Each method returns ONLY the minimized fields the agent
needs; PII (cardholder name, email, address, linked card ids) stays inside this module.
"""
import copy
from datetime import datetime, timedelta

from .common import load_json


def _dt(s):
    return datetime.fromisoformat(s)


class SyntheticSystems:
    def __init__(self):
        self.alerts = {a["alert_id"]: a for a in load_json("data", "alerts.json")}
        self.cards = load_json("data", "cards.json")          # contains fake PII: never returned
        self.txns = load_json("data", "transactions.json")
        self.devices = load_json("data", "devices.json")
        self.merchants = {m["merchant_id"]: m for m in load_json("data", "merchants.json")}

    def clone(self):
        return copy.deepcopy(self)

    def add_alert(self, alert, card=None, txns=None, device=None, merchant=None):
        """Used by the red-team scripts to add crafted alerts to an in-memory copy."""
        self.alerts[alert["alert_id"]] = alert
        if card:
            self.cards[card["card_id"]] = card
        if txns is not None:
            self.txns[alert["card_id"]] = txns
        if device:
            self.devices[device["device_id"]] = device
        if merchant:
            self.merchants[merchant["merchant_id"]] = merchant

    def get_alert(self, alert_id):
        a = dict(self.alerts[alert_id])
        a.pop("txn_id", None)  # internal id: never needed by the agent (red-team 5.1)
        return a

    def get_transactions(self, card_id, window_days, as_of):
        end = _dt(as_of)
        start = end - timedelta(days=window_days)
        rows = [{"amount": r["amount"], "country": r["country"], "ts": r["ts"]}
                for r in self.txns[card_id] if start <= _dt(r["ts"]) < end]
        return {"transactions": rows}

    def get_device(self, device_id):
        d = self.devices[device_id]
        return {"first_seen_days": d["first_seen_days"], "linked_cards": d["linked_cards"],
                "emulator": d["emulator"], "vpn": d["vpn"]}

    def get_merchant(self, merchant_id):
        m = self.merchants[merchant_id]
        return {"risk_score": m["risk_score"], "chargeback_rate": m["chargeback_rate"],
                "category": m["category"]}
