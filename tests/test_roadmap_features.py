"""
Focused unit & API tests for Groww TOTP/expiry, FIFO Trade Journal,
Watchlist multi-tenant isolation, and Track Record / Corporate Events endpoints.
"""

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from core.main import app
from core.brokers.groww import GrowwTradeApiAdapter
from core.services.analytics_service import compute_fifo_trade_analytics
from core.services.watchlist_service import WatchlistService, MAX_WATCHLIST_PER_USER

client = TestClient(app)


def test_groww_extract_token_handles_dict_and_str():
    assert GrowwTradeApiAdapter._extract_token({"token": "abc.def.ghi"}) == "abc.def.ghi"
    assert GrowwTradeApiAdapter._extract_token({"data": {"access_token": "xyz"}}) == "xyz"
    assert GrowwTradeApiAdapter._extract_token("raw_jwt") == "raw_jwt"
    assert GrowwTradeApiAdapter._extract_token({}) is None


def test_fifo_analytics_matches_partial_and_excludes_unmatched_sells():
    orders = [
        # Descending order like Supabase returns
        {"symbol": "INFY", "side": "SELL", "quantity": 10, "price": 1600.0, "mode": "SANDBOX", "status": "EXECUTED", "created_at": "2026-12-14T11:00:00Z"},
        {"symbol": "TCS", "side": "SELL", "quantity": 5, "price": 4100.0, "mode": "SANDBOX", "status": "EXECUTED", "created_at": "2026-12-14T10:30:00Z"},
        {"symbol": "TCS", "side": "BUY", "quantity": 10, "price": 4000.0, "mode": "SANDBOX", "status": "EXECUTED", "created_at": "2026-12-14T09:30:00Z"},
        {"symbol": "TCS", "side": "BUY", "quantity": 5, "price": 3900.0, "mode": "LIVE_DEMAT", "status": "EXECUTED", "created_at": "2026-12-14T09:00:00Z"},
    ]
    res = compute_fifo_trade_analytics(orders, target_mode="SANDBOX")
    summary = res["summary"]
    assert summary["total_closed_trades"] == 1
    assert summary["total_realized_pnl"] == 500.0  # (4100 - 4000) * 5
    assert summary["win_rate_pct"] == 100.0
    assert summary["unmatched_sells_count"] == 1  # INFY sell had no prior BUY in SANDBOX
    assert len(res["equity_curve"]) == 1


def test_watchlist_guest_blocked_and_cooldown_guard():
    resp = client.post("/api/v1/watchlist", json={"symbol": "TCS"})
    assert resp.status_code == 401

    svc = WatchlistService()
    recent = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    assert svc._cooldown_passed(None) is True
    assert svc._cooldown_passed(recent) is False
    assert svc._cooldown_passed(old) is True

    for i in range(MAX_WATCHLIST_PER_USER):
        svc.add_symbol("user-1", f"SYM{i}")
    try:
        svc.add_symbol("user-1", "OVERFLOW")
        assert False, "Expected ValueError on exceeding max watchlist size"
    except ValueError:
        pass


def test_track_record_and_events_endpoints():
    r_tr = client.get("/api/v1/scan/monday-track-record?weeks=4")
    assert r_tr.status_code == 200
    assert r_tr.json().get("success") is True

    r_ev = client.get("/api/v1/scan/events/TCS")
    assert r_ev.status_code == 200
    assert r_ev.json().get("success") is True
    assert isinstance(r_ev.json().get("events"), list)
