"""
Progress registry for the daily-feature build.

The cold build of {market}_daily.parquet takes 20-240s (measured: NQ 223s) and
runs inside a request handler — until now the UI showed a blank pane the whole
time (Timon 2026-07-23). The builder reports its per-day loop here; a status
endpoint exposes it so the frontend can poll and show real progress + ETA
instead of a spinner.

Thread-safe: handlers run in uvicorn's threadpool, so a status request is
served WHILE another thread builds.
"""

import time
import threading

_lock = threading.Lock()
_state: dict[str, dict] = {}


def start(market: str, total: int) -> None:
    with _lock:
        _state[market] = {
            "total": int(total),
            "done": 0,
            "started_at": time.monotonic(),
        }


def report(market: str, done: int) -> None:
    with _lock:
        s = _state.get(market)
        if s is not None:
            s["done"] = int(done)


def finish(market: str) -> None:
    """Remove the entry — on success AND on failure. A stale 'building' entry
    would make the UI show a progress bar forever."""
    with _lock:
        _state.pop(market, None)


def get(market: str) -> dict | None:
    """Snapshot: {done, total, pct, eta_seconds} or None if not building."""
    with _lock:
        s = _state.get(market)
        if s is None:
            return None
        done, total = s["done"], s["total"]
        elapsed = time.monotonic() - s["started_at"]
        eta = None
        if done > 0 and total > done:
            eta = elapsed / done * (total - done)
        return {
            "done": done,
            "total": total,
            "pct": round(100 * done / total, 1) if total else 0.0,
            "eta_seconds": None if eta is None else round(eta),
        }
