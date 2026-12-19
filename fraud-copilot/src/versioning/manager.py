"""Version registry: which agent version is active, and a history that makes rollback auditable."""
import time

from ..common import load_json, save_json, append_jsonl, path

HISTORY = path("logs", "version_history.jsonl")


def _cfg():
    return load_json("config", "versions.json")


def get_active():
    return _cfg()["active"]


def get_version(name=None, overrides=None):
    cfg = _cfg()
    name = name or cfg["active"]
    if name not in cfg["versions"]:
        raise KeyError(f"unknown version {name}; have {list(cfg['versions'])}")
    v = dict(cfg["versions"][name])
    v.update(overrides or {})
    v["name"] = name
    return v


def list_versions():
    return list(_cfg()["versions"])


def set_active(name, reason, kind="switch"):
    cfg = _cfg()
    if name not in cfg["versions"]:
        raise KeyError(f"unknown version {name}")
    prev = cfg["active"]
    cfg["active"] = name
    save_json(cfg, "config", "versions.json")
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "from": prev, "to": name, "reason": reason}
    append_jsonl(rec, HISTORY)
    return rec


def rollback(reason, to=None):
    """Roll back to `to`, or to the version that was active before the most recent switch."""
    if to is None:
        hist = read_history()
        prior = [h for h in hist if h["to"] == get_active() and h["from"] != get_active()]
        if not prior:
            raise RuntimeError("no earlier version recorded; pass --to explicitly")
        to = prior[-1]["from"]
    return set_active(to, reason, kind="rollback")


def read_history():
    import json, os
    if not os.path.exists(HISTORY):
        return []
    with open(HISTORY, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
