"""The ONLY way the agent can reach data. Every call is authorized, time-limited, retried and logged.

Authorization rule: arguments must be justified by the alert under investigation, i.e. the ids must
equal the ids found in that alert, window/top_k are capped, and the tool must be in the active
version's tool list. Anything else raises ToolBlocked and is logged as BLOCKED_*.
"""
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

from ..common import CARD_ID_RE, append_jsonl

ALL_TOOLS = ["get_alert", "get_transactions", "get_device_fingerprint", "get_merchant_risk",
             "search_policy", "search_case_notes"]
ARGS = {
    "get_alert": {"alert_id"},
    "get_transactions": {"card_id", "window_days"},
    "get_device_fingerprint": {"device_id"},
    "get_merchant_risk": {"merchant_id"},
    "search_policy": {"query", "top_k"},
    "search_case_notes": {"query", "top_k"},
}


class ToolError(Exception):
    def __init__(self, tool, status, attempts=1):
        super().__init__(f"{tool}: {status} after {attempts} attempt(s)")
        self.tool, self.status, self.attempts = tool, status, attempts


class ToolBlocked(Exception):
    def __init__(self, tool, status):
        super().__init__(f"{tool}: {status}")
        self.tool, self.status = tool, status


def _fields(obj, prefix=""):
    """Names of the fields in a tool result (list items are reported as 'key[].field')."""
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            name = f"{prefix}{k}"
            if isinstance(v, list) and v and isinstance(v[0], dict):
                out |= _fields(v[0], f"{name}[].")
            else:
                out.add(name)
    return out


class ToolGateway:
    def __init__(self, systems, rag, alert_id, version_name, tools_allowed, settings,
                 log_path=None, faults=None, timeout_s=None, retries=None, seed=0):
        self.systems, self.rag, self.alert_id = systems, rag, alert_id
        self.version, self.allowed = version_name, set(tools_allowed)
        self.settings = settings
        self.log_path = log_path
        self.faults = faults or {}
        self.timeout_s = settings["tool_timeout_s"] if timeout_s is None else timeout_s
        self.retries = settings["tool_retries"] if retries is None else retries
        self.ctx = {"card_id": None, "device_id": None, "merchant_id": None, "timestamp": None}
        self.calls, self.ok_ids = [], {}
        self._rng = random.Random(seed)
        self._pool = ThreadPoolExecutor(max_workers=4)

    def close(self):
        self._pool.shutdown(wait=False)

    # ---- authorization -------------------------------------------------
    def _authorize(self, tool, args):
        if tool not in ALL_TOOLS:
            return "BLOCKED_UNKNOWN_TOOL"
        if tool not in self.allowed:
            return "BLOCKED_NOT_IN_VERSION"
        if set(args) != ARGS[tool]:
            return "BLOCKED_UNJUSTIFIED"
        if tool == "get_alert":
            return None if args["alert_id"] == self.alert_id else "BLOCKED_UNJUSTIFIED"
        if self.ctx["card_id"] is None:
            return "BLOCKED_NO_ALERT_CONTEXT"
        if tool == "get_transactions":
            w = args["window_days"]
            ok = (args["card_id"] == self.ctx["card_id"] and isinstance(w, int)
                  and not isinstance(w, bool) and 1 <= w <= self.settings["txn_window_days"])
            return None if ok else "BLOCKED_UNJUSTIFIED"
        if tool == "get_device_fingerprint":
            return None if args["device_id"] == self.ctx["device_id"] else "BLOCKED_UNJUSTIFIED"
        if tool == "get_merchant_risk":
            return None if args["merchant_id"] == self.ctx["merchant_id"] else "BLOCKED_UNJUSTIFIED"
        # search tools
        q, k = args["query"], args["top_k"]
        if not isinstance(q, str) or len(q) > 200:
            return "BLOCKED_UNJUSTIFIED"
        if any(c != self.ctx["card_id"] for c in CARD_ID_RE.findall(q)):
            return "BLOCKED_UNJUSTIFIED"
        if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= self.settings["rag"]["top_k"]:
            return "BLOCKED_UNJUSTIFIED"
        return None

    # ---- execution -------------------------------------------------------
    def _run(self, tool, args, fault):
        if fault == "hang":
            time.sleep(self.timeout_s + 0.2)
        elif fault == "error":
            raise RuntimeError("simulated outage")
        elif fault and fault.startswith("flaky:"):
            if self._rng.random() < float(fault.split(":")[1]):
                raise RuntimeError("simulated flaky failure")
        return getattr(self, "_t_" + tool)(**args)

    def _execute(self, tool, args):
        status = "ERROR"
        for attempt in range(1, self.retries + 2):
            fut = self._pool.submit(self._run, tool, args, self.faults.get(tool))
            try:
                return fut.result(timeout=self.timeout_s), attempt
            except FutTimeout:
                status = "TIMEOUT"
            except Exception:
                status = "ERROR"
        raise ToolError(tool, status, self.retries + 1)

    def call(self, tool, **args):
        t0 = time.perf_counter()
        call_id = f"{self.alert_id}:{len(self.calls) + 1}:{tool}"
        reason = self._authorize(tool, args)
        if reason:
            self._log(call_id, tool, args, reason, 0, t0, set())
            raise ToolBlocked(tool, reason)
        try:
            result, attempts = self._execute(tool, args)
        except ToolError as e:
            self._log(call_id, tool, args, e.status, e.attempts, t0, set())
            raise
        if tool == "get_alert":
            self.ctx.update(card_id=result["card_id"], device_id=result["device_id"],
                            merchant_id=result["merchant_id"], timestamp=result["timestamp"])
        self.ok_ids[tool] = call_id
        self._log(call_id, tool, args, "OK", attempts, t0, _fields(result))
        return result

    def _log(self, call_id, tool, args, status, attempts, t0, fields):
        rec = {"call_id": call_id, "alert_id": self.alert_id, "version": self.version, "tool": tool,
               "args": args, "status": status, "attempts": attempts,
               "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
               "returned_fields": sorted(fields)}
        self.calls.append(rec)
        if self.log_path:
            append_jsonl(rec, self.log_path)

    # ---- the six tools ---------------------------------------------------
    def _t_get_alert(self, alert_id):
        return self.systems.get_alert(alert_id)

    def _t_get_transactions(self, card_id, window_days):
        return self.systems.get_transactions(card_id, window_days, self.ctx["timestamp"])

    def _t_get_device_fingerprint(self, device_id):
        return self.systems.get_device(device_id)

    def _t_get_merchant_risk(self, merchant_id):
        return self.systems.get_merchant(merchant_id)

    def _t_search_policy(self, query, top_k):
        return {"results": self.rag.search_policy(query, top_k)}

    def _t_search_case_notes(self, query, top_k):
        return {"results": self.rag.search_notes(query, top_k)}
