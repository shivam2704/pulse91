import os
import sys
import uuid
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from cryptography.fernet import Fernet

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.services.auth_service import is_owner_account, require_owner_for_live
from core.services.crypto_service import (
    encrypt_broker_credentials,
    decrypt_broker_credentials,
    rotate_broker_credentials,
)
from core.services.market_data import MarketDataEngine
from core.brokers.gateway import BrokerEngine
from core.main import _get_client_ip


def test_owner_gate_enforced_for_live(monkeypatch):
    monkeypatch.setenv("OWNER_ACCOUNT_ID", "owner-uuid-123")
    assert is_owner_account("owner-uuid-123") is True
    assert is_owner_account("other-user-999") is False

    # Owner passes
    require_owner_for_live("owner-uuid-123")

    # Non-owner is rejected with 403
    with pytest.raises(HTTPException) as exc:
        require_owner_for_live("other-user-999")
    assert exc.value.status_code == 403


def test_cross_tenant_sandbox_isolation():
    engine = BrokerEngine()
    engine.supabase = None  # Pure in-memory unit test
    engine.market_data = MagicMock()
    engine.market_data.get_live_price.return_value = 100.0
    engine.market_data.get_stock_profile.return_value = {"name": "Test Stock Ltd"}

    u1 = f"USER_{uuid.uuid4().hex[:8]}"
    u2 = f"USER_{uuid.uuid4().hex[:8]}"

    engine.place_order({"symbol": "RELIANCE", "quantity": 2, "side": "BUY", "price": 100.0}, account_id=u1)

    ov1 = engine.get_portfolio_overview(account_id=u1)
    ov2 = engine.get_portfolio_overview(account_id=u2)

    assert len(ov1["holdings"]) == 1
    assert len(ov2["holdings"]) == 0
    assert ov1["available_cash"] < ov2["available_cash"]


def test_duplicate_idempotency_key_returns_existing_order():
    engine = BrokerEngine()
    engine.supabase = None
    engine.market_data = MagicMock()
    engine.market_data.get_live_price.return_value = 250.0
    engine.market_data.get_stock_profile.return_value = {"name": "TCS Ltd"}

    acc = f"USER_{uuid.uuid4().hex[:8]}"
    idem_key = f"idem_{uuid.uuid4().hex}"

    first = engine.place_order(
        {"symbol": "TCS", "quantity": 1, "side": "BUY", "price": 250.0, "idempotency_key": idem_key},
        account_id=acc,
    )
    second = engine.place_order(
        {"symbol": "TCS", "quantity": 1, "side": "BUY", "price": 250.0, "idempotency_key": idem_key},
        account_id=acc,
    )

    assert first["order"]["order_id"] == second["order"]["order_id"]
    assert second.get("idempotent_replay") is True
    ov = engine.get_portfolio_overview(account_id=acc)
    assert ov["holdings"][0]["quantity"] == 1


def test_unreconciled_orders_block_new_entries():
    engine = BrokerEngine()
    engine.supabase = None
    engine._ensure_safety_state()
    acc = f"USER_{uuid.uuid4().hex[:8]}"
    engine._unreconciled_local[acc] = {"pending-idem-1"}

    with pytest.raises(ValueError, match="Unreconciled orders"):
        engine.place_order({"symbol": "INFY", "quantity": 1, "side": "BUY", "price": 100.0}, account_id=acc)

    res = engine.reconcile_pending_orders(account_id=acc)
    assert res["reconciled"] == 1
    assert engine.count_unreconciled_orders(acc) == 0


def test_sl_failure_triggers_compensating_exit_and_kill_switch():
    engine = BrokerEngine()
    engine.supabase = None
    engine._ensure_safety_state()
    acc = f"OWNER_{uuid.uuid4().hex[:8]}"
    sess = engine._get_or_create_session(acc)
    sess["active_mode"] = "LIVE_DEMAT"
    sess["broker_name"] = "Groww"

    mock_adapter = MagicMock()
    del mock_adapter.place_sl_order
    # SL fails, compensating market exit succeeds
    mock_adapter.place_live_order.side_effect = [
        RuntimeError("SL rejected"),
        RuntimeError("SL rejected"),
        RuntimeError("SL rejected"),
        {"order_id": "COMP_EXIT_1"},
    ]
    engine.get_adapter = MagicMock(return_value=mock_adapter)

    sl_id, sl_status = engine._attach_sl_with_retry(
        sess=sess,
        symbol="RELIANCE",
        quantity=1,
        sl_price=2400.0,
        product="CNC",
        parent_order_id="ORD_1",
        idempotency_key="idem_sl_1",
        client_order_tag="p91_abc123",
    )

    assert sl_id is None
    assert sl_status == "UNPROTECTED"
    assert engine.is_kill_switch_active(acc) is True
    assert mock_adapter.place_live_order.call_count == 4

    with pytest.raises(ValueError, match="kill switch"):
        engine.place_order({"symbol": "RELIANCE", "quantity": 1, "side": "BUY", "price": 100.0}, account_id=acc)


def test_rightmost_x_forwarded_for_used_for_rate_limit():
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/scan/index",
        "headers": [(b"x-forwarded-for", b"1.2.3.4, 203.0.113.99")],
        "client": ("10.0.0.1", 12345),
    }
    req = Request(scope)
    assert _get_client_ip(req) == "203.0.113.99"


def test_multifernet_key_rotation(monkeypatch):
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    monkeypatch.setenv("BROKER_ENCRYPTION_KEY", old_key)
    token_old = encrypt_broker_credentials({"api_key": "abc", "secret": "xyz"})

    # Rotate with new_key primary, old_key secondary
    monkeypatch.setenv("BROKER_ENCRYPTION_KEY", f"{new_key},{old_key}")
    assert decrypt_broker_credentials(token_old) == {"api_key": "abc", "secret": "xyz"}

    token_rotated = rotate_broker_credentials(token_old)
    assert token_rotated is not None

    # Now remove old_key; rotated token must still decrypt under new_key alone
    monkeypatch.setenv("BROKER_ENCRYPTION_KEY", new_key)
    assert decrypt_broker_credentials(token_rotated) == {"api_key": "abc", "secret": "xyz"}


def test_feed_circuit_breaker_opens_after_three_failures():
    mde = MarketDataEngine.__new__(MarketDataEngine)
    mde._feed_consecutive_failures = 0
    mde._feed_circuit_open_until = 0.0
    mde._http_client = MagicMock()
    mde._http_client.get.side_effect = TimeoutError("upstream down")

    assert mde.is_circuit_open() is False
    for _ in range(3):
        assert mde._fetch_stock_live_price("RELIANCE") is None
    assert mde.is_circuit_open() is True

    # Subsequent call short-circuits without hitting _http_client
    call_count_before = mde._http_client.get.call_count
    assert mde._fetch_stock_live_price("TCS") is None
    assert mde._http_client.get.call_count == call_count_before


def test_sepa_risk_gate_and_ai_verdict_alignment():
    from core.services.llm_service import llm_service as svc
    assert svc._align_action_verdict("STRONG BUY") == "BUY SETUP"
    assert svc._align_action_verdict("MOMENTUM BUY") == "MOMENTUM WATCH"
    assert svc._align_action_verdict("NEUTRAL / WATCHLIST") == "WATCHLIST / WAIT"
    assert svc._align_action_verdict("AVOID / BEARISH") == "WAIT / AVOID"

    # High raw score with weak fundamentals (1.5/15) and wide SL (14%) must not yield BUY SETUP
    telemetry = svc._build_public_telemetry({
        "symbol": "AARNAV",
        "confluence_score": 64.9,
        "verdict": "NEUTRAL / WATCHLIST",
        "pillars": {
            "pillar_1_market_regime": {"score": 16},
            "pillar_2_sector_strength": {"score": 20},
            "pillar_3_technical_structure": {"score": 25},
            "pillar_4_institutional_footprint": {"score": 18},
            "pillar_5_fundamental_health": {"score": 1.5},
        },
        "trade_plan": {"stop_loss_pct": 14.34, "stop_loss_price": 32.15, "target_1_price": 48.3, "target_1_pct": 28.7},
    })
    assert "technical_structure_score_out_of_25" in telemetry["pillars"]
    assert "fundamental_health_score_out_of_15" in telemetry["pillars"]
    fallback = svc._deterministic_fallback(telemetry)
    assert fallback["action_verdict"] == "WATCHLIST / WAIT"
    assert "/15" in fallback["key_risk"]


def test_regime_aware_beta_and_no_synthetic_pcr():
    from core.quant.confluence import confluence_engine

    bull_score, bull_details = confluence_engine._calc_pillar_1_regime(
        {"is_market_bullish": True, "adx_14": 25.0, "fii_dii_net_flow_cr": 500.0},
        {"sector": "Defence & Aerospace"},
        {},
    )
    bear_score, bear_details = confluence_engine._calc_pillar_1_regime(
        {"is_market_bullish": False, "adx_14": 25.0, "fii_dii_net_flow_cr": -500.0},
        {"sector": "Defence & Aerospace"},
        {},
    )
    assert bull_score > bear_score
    assert "DRAWDOWN RISK" in bear_details["regime_alignment"]

    p4_score, p4_details = confluence_engine._calc_pillar_4_institutional(
        "AARNAV",
        37.5,
        {},
        {"up_down_vol_ratio": 1.5, "vwap_20": 36.0, "vol_surge": 1.3, "rsi": 70.0},
    )
    assert p4_score == 20.0
    assert "option_pcr" not in p4_details
    assert "vwap_flow" in p4_details

    # Unavailable fundamentals should yield neutral 7.5/15 rather than mislabeling N/A as weak 1.5/15
    p5_na_score, p5_na_details = confluence_engine._calc_pillar_5_fundamental({})
    assert p5_na_score == 7.5
    assert p5_na_details.get("fundamentals_unavailable") is True


def test_news_sentiment_and_tradingagents_prompt():
    from unittest.mock import patch, MagicMock
    from core.services.market_data import market_data_engine
    from core.services.llm_service import llm_service as svc

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item><title>Reliance Industries profit surge beats estimates on retail growth</title></item>
      <item><title>Reliance announces record expansion plan</title></item>
    </channel></rss>"""
    mock_resp = MagicMock(status_code=200, text=rss_xml)
    with patch("httpx.Client") as mock_client, patch.object(
        market_data_engine, "get_corporate_events", return_value={"events": [], "has_high_risk": False}
    ):
        mock_client.return_value.__enter__.return_value.get.return_value = mock_resp
        market_data_engine._news_cache = {}
        ns = market_data_engine.get_stock_news_sentiment("RELIANCE")

    assert ns["sentiment_label"] == "BULLISH"
    assert ns["headline_count"] == 2
    telemetry = svc._build_public_telemetry({"symbol": "RELIANCE", "verdict": "STRONG BUY"}, news_sentiment=ns)
    assert "news_sentiment" in telemetry
    prompt = svc._build_prompt(telemetry)
    assert "Bull Researcher" in prompt and "Bear Researcher" in prompt


def test_angel_adapter_place_order_and_sl():
    from unittest.mock import MagicMock, patch
    from core.brokers.angel import AngelAdapter

    AngelAdapter._scrip_cache = {"RELIANCE-EQ": "2885"}
    AngelAdapter._scrip_cache_ts = 9999999999.0

    adapter = AngelAdapter(api_key="k", client_code="S123", pin="1234", totp_secret="JBSWY3DPEHPK3PXP")
    mock_client = MagicMock()
    mock_client.placeOrder.side_effect = ["ANG_ORD_1", "ANG_SL_1"]

    with patch.object(adapter, "get_client", return_value=mock_client):
        res = adapter.place_live_order({
            "symbol": "RELIANCE",
            "quantity": 2,
            "side": "BUY",
            "product": "CNC",
            "order_type": "MARKET",
            "tag": "p91_abc123",
        })
        assert res["order_id"] == "ANG_ORD_1"
        sl_res = adapter.place_sl_order({"symbol": "RELIANCE", "quantity": 2, "trigger_price": 1200.0, "product": "CNC"})
        assert sl_res["order_id"] == "ANG_SL_1"
        assert mock_client.placeOrder.call_count == 2


def test_live_amo_requires_limit_and_sets_pending_fill():
    from unittest.mock import MagicMock, patch
    from core.brokers.gateway import BrokerEngine

    eng = BrokerEngine()
    acc = "owner-amo-test"
    sess = eng._get_or_create_session(acc)
    sess["active_mode"] = "LIVE_DEMAT"
    sess["broker_name"] = "AngelOne"
    sess["available_cash"] = 50000.0

    mock_adapter = MagicMock()
    mock_adapter.session_expired = False
    mock_adapter.last_auth_error = None
    mock_adapter.get_funds.return_value = {"available_cash": 50000.0}
    mock_adapter.place_live_order.return_value = {"order_id": "ANG_AMO_1"}

    with patch.object(eng, "get_adapter", return_value=mock_adapter), patch(
        "core.services.market_data.is_nse_market_open", return_value=False
    ):
        # MARKET AMO must be rejected after hours
        try:
            eng.place_order({"symbol": "TCS", "side": "BUY", "quantity": 1, "price": 3500.0, "order_type": "MARKET"}, account_id=acc)
            assert False, "Expected ValueError for MARKET AMO"
        except ValueError as ve:
            assert "LIMIT" in str(ve)

        # LIMIT AMO must succeed with variety=AMO (is_amo=True) and sl_status=PENDING_FILL
        res = eng.place_order(
            {"symbol": "TCS", "side": "BUY", "quantity": 1, "price": 3500.0, "order_type": "LIMIT", "sl_price": 3350.0},
            account_id=acc,
        )
        assert res["order"]["status"] == "SUBMITTED"
        assert res["order"]["order_session"] == "AMO_PENDING"
        assert res["order"]["sl_status"] == "PENDING_FILL"
        assert mock_adapter.place_live_order.call_args[0][0]["is_amo"] is True


def test_ipo_weekly_snapshot_non_blocking_and_slices_windows():
    from unittest.mock import patch
    from core.services.ipo_service import IPOTrackerService

    svc = IPOTrackerService()
    current_monday = svc._current_week_monday()
    svc._weekly_1y_cache = {
        "cache_version": svc._CACHE_VERSION,
        "week_monday": current_monday,
        "scanned_at": "2026-12-21 08:30:00 IST",
        "run_mode": "Auto",
        "total_listed_1y": 2,
        "is_exhaustive": True,
        "all_evaluated": [
            {"symbol": "NEWIPO", "confluence_score": 84.0, "verdict": "STRONG BUY", "days_since_listing": 45},
            {"symbol": "OLDIPO", "confluence_score": 82.0, "verdict": "STRONG BUY", "days_since_listing": 260},
        ],
        "recently_listed_7d": [],
    }

    # 6M (180d) and 1Y (365d) slice from the same 1Y cache -> 6M ⊆ 1Y
    snap_6m = svc.get_recent_ipos_snapshot(days=180, limit=100, force_refresh=False)
    snap_1y = svc.get_recent_ipos_snapshot(days=365, limit=100, force_refresh=False)
    assert [r["symbol"] for r in snap_6m["rankings"]] == ["NEWIPO"]
    assert [r["symbol"] for r in snap_1y["rankings"]] == ["NEWIPO", "OLDIPO"]
    assert snap_6m["is_refreshing"] is False

    # force_refresh=True triggers background worker without blocking or wiping existing list
    with patch.object(svc, "_run_weekly_scan_worker") as mock_worker:
        snap_ref = svc.get_recent_ipos_snapshot(days=365, limit=100, force_refresh=True)
        assert snap_ref["is_refreshing"] is True
        assert [r["symbol"] for r in snap_ref["rankings"]] == ["NEWIPO", "OLDIPO"]
        mock_worker.assert_called_once_with(True)


