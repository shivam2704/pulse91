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
    assert "fundamental_health_score_out_of_20" in telemetry["pillars"]
    fallback = svc._deterministic_fallback(telemetry)
    assert fallback["action_verdict"] == "WATCHLIST / WAIT"
    assert "/20" in fallback["key_risk"]


def test_regime_aware_beta_and_no_synthetic_pcr():
    from core.quant.confluence import confluence_engine

    bull_score, bull_details = confluence_engine._calc_pillar_1_regime(
        {"is_market_bullish": True, "adx_14": 25.0, "fii_dii_net_flow_cr": 500.0},
        {"sector": "Capital Goods"},
        {},
    )
    bear_score, bear_details = confluence_engine._calc_pillar_1_regime(
        {"is_market_bullish": False, "adx_14": 25.0, "fii_dii_net_flow_cr": -500.0},
        {"sector": "Capital Goods"},
        {},
    )
    assert bull_score > bear_score
    assert "DRAWDOWN RISK" in bear_details["regime_alignment"]

    # Pillar 4 v2 uses real NSE delivery % + FII/DII shareholding (no synthetic PCR)
    p4_score, p4_details = confluence_engine._calc_pillar_4_institutional(
        "LEADER",
        500.0,
        {
            "available": True,
            "inst_pct": 28.0,
            "fii_pct": 14.0,
            "dii_pct": 14.0,
            "promoter_pct": 55.0,
            "fii_delta_qoq": 0.8,
            "dii_delta_qoq": 0.6,
            "inst_delta_qoq": 1.4,
            "promoter_delta_qoq": 0.0,
            "pledged_pct": 0.0,
        },
        {"deliv_pct": 62.0, "series": "EQ", "no_of_trades": 25000},
        {"up_down_vol_ratio": 1.5, "vwap_20": 480.0, "day_change_pct": 1.2, "adtv_20_cr": 150.0},
    )
    assert p4_score == 25.0
    assert "option_pcr" not in p4_details
    assert "NSE Delivery" in p4_details["delivery_percentage"]

    # Pure Promoter + Public (0% FII/DII) scores dramatically lower on institutional pillar
    p4_prom_only, p4_prom_details = confluence_engine._calc_pillar_4_institutional(
        "MICRO",
        50.0,
        {
            "available": True,
            "inst_pct": 0.0,
            "fii_pct": 0.0,
            "dii_pct": 0.0,
            "promoter_pct": 70.0,
            "fii_delta_qoq": 0.0,
            "dii_delta_qoq": 0.0,
            "inst_delta_qoq": 0.0,
            "promoter_delta_qoq": 0.0,
            "pledged_pct": None,
        },
        {"deliv_pct": 25.0, "series": "EQ"},
        {"up_down_vol_ratio": 0.5, "vwap_20": 50.0, "day_change_pct": 0.0},
    )
    assert p4_prom_only < 6.0
    assert "Promoter + Public Only" in p4_prom_details["vwap_flow"]

    # Unavailable fundamentals should yield conservative 4.5/20 (never free neutral 7.5/15 bypass)
    p5_na_score, p5_na_details = confluence_engine._calc_pillar_5_fundamental({})
    assert p5_na_score == 4.5
    assert p5_na_details.get("fundamentals_unavailable") is True


def test_scoring_v2_blocks_flat_illiquid_promoter_only_and_empty_candles():
    from unittest.mock import patch
    from core.quant.confluence import confluence_engine
    from core.quant.scanner import IndexScannerEngine

    bull_regime = {
        "is_market_bullish": True,
        "adx_14": 24.0,
        "fii_dii_net_flow_cr": 1200.0,
        "nifty_ret_63d": 2.0,
        "nifty_ret_126d": 5.0,
    }

    # 1. Empty candles must return UNRATED / 0.0 (never ~70)
    with patch.object(confluence_engine.market_data, "get_stock_profile", return_value={"symbol": "GHOST", "name": "Ghost Ltd", "sector": "NSE Equity", "ltp": 100.0}), \
         patch.object(confluence_engine.market_data, "get_market_regime", return_value=bull_regime), \
         patch.object(confluence_engine.market_data, "generate_candles", return_value=[]), \
         patch.object(confluence_engine.market_data, "get_shareholding_pattern", return_value={"available": False}), \
         patch.object(confluence_engine.market_data, "get_bhavcopy_entry", return_value=None):
        res_empty = confluence_engine.evaluate_stock("GHOST")
    assert res_empty["scored"] is False
    assert res_empty["confluence_score"] == 0.0
    assert res_empty["verdict"] == "INSUFFICIENT DATA"
    assert res_empty["score_explanation"]["gated"] is True

    # 2. Flat, low-volume, Promoter+Public-only stock must be capped well below 65
    flat_candles = [
        {"time": i, "open": 100.0, "high": 100.2, "low": 99.8, "close": 100.0, "volume": 500}
        for i in range(250)
    ]
    with patch.object(confluence_engine.market_data, "get_stock_profile", return_value={"symbol": "DEAD", "name": "Dead Co", "sector": "NSE Equity", "ltp": 100.0}), \
         patch.object(confluence_engine.market_data, "get_market_regime", return_value=bull_regime), \
         patch.object(confluence_engine.market_data, "generate_candles", return_value=flat_candles), \
         patch.object(confluence_engine.market_data, "get_shareholding_pattern", return_value={
             "available": True, "inst_pct": 0.0, "fii_pct": 0.0, "dii_pct": 0.0, "promoter_pct": 74.0, "pledged_pct": 30.0
         }), \
         patch.object(confluence_engine.market_data, "get_bhavcopy_entry", return_value={
             "series": "BE", "no_of_trades": 40, "deliv_pct": 90.0, "turnover_cr": 0.01
         }):
        res_dead = confluence_engine.evaluate_stock("DEAD")
    assert res_dead["confluence_score"] <= 49.9
    assert len(res_dead["gate_flags"]) >= 3
    assert res_dead["verdict"] in ("NEUTRAL / WATCHLIST", "AVOID / BEARISH")
    assert len(res_dead["score_explanation"]["drags"]) >= 2

    # 3. Cross-sectional RS rank populates 1-99 percentiles accurately
    sample = [
        {"scored": True, "strategy_tags": [], "quality_metrics": {"bars_count": 250}, "trend_template": {"ibd_rs_raw": float(i), "has_full_history": True, "criteria_breakdown": {"c1_price_above_150_200": True, "c2_150_above_200": True, "c3_200_trending_up": True, "c4_50_above_150_200": True, "c5_price_above_50": True, "c6_price_30pct_above_52w_low": True, "c7_price_within_25pct_52w_high": True, "c8_rs_rank_above_70": False}}}
        for i in range(10)
    ]
    IndexScannerEngine._apply_cross_sectional_rs_rank(sample)
    assert sample[-1]["trend_template"]["rs_rank"] == 99
    assert sample[-1]["trend_template"]["criteria_breakdown"]["c8_rs_rank_above_70"] is True
    assert sample[0]["trend_template"]["rs_rank"] < 20
    assert sample[0]["trend_template"]["criteria_breakdown"]["c8_rs_rank_above_70"] is False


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

        # After-hours AMO LIMIT order must still send variety='NORMAL' (Angel rejects 'AMO' with AB1007)
        mock_client.placeOrder.side_effect = ["ANG_AMO_N1"]
        amo_res = adapter.place_live_order({
            "symbol": "RELIANCE",
            "quantity": 1,
            "side": "BUY",
            "product": "CNC",
            "order_type": "LIMIT",
            "price": 1250.0,
            "is_amo": True,
        })
        assert amo_res["order_id"] == "ANG_AMO_N1"
        assert mock_client.placeOrder.call_args[0][0]["variety"] == "NORMAL"

        # Native GTT OCO + fallback single SL GTT
        mock_client.gttCreateRule.return_value = "GTT_777"
        gtt_res = adapter.place_gtt_oco("RELIANCE", 1, target_price=1400.0, sl_price=1200.0, product="CNC")
        assert gtt_res["gtt_id"] == "GTT_777"
        assert gtt_res["type"] == "OCO"
        assert mock_client.gttCreateRule.call_args[0][0]["gttType"] == "OCO"
        assert mock_client.gttCreateRule.call_args[0][0]["stoplosstriggerprice"] == 1200.0


def test_live_amo_requires_limit_and_sets_pending_fill():
    from unittest.mock import MagicMock, patch
    from core.brokers.gateway import BrokerEngine

    eng = BrokerEngine()
    eng.supabase = None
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


def test_security_and_trading_safety_loophole_fixes(monkeypatch):
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from core.main import app
    from core.services.alerts import AlertService, _validate_public_webhook_url
    from core.models.orders import OrderPayload
    from core.services.auth_service import is_owner_account

    # 1. AlertService.set_config supports account_id and validates SSRF
    svc = AlertService()
    with pytest.raises(ValueError):
        svc.set_config(phone="+919999999999", webhook="https://127.0.0.1/hook", account_id="user-x")
    with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("169.254.169.254", 443))]):
        with pytest.raises(ValueError, match="private or internal"):
            _validate_public_webhook_url("https://metadata.evil.example/hook")

    # 2. Guests cannot spam /telegram/test or spoof /telegram/config
    client = TestClient(app)
    assert client.post("/api/v1/alerts/telegram/test", json={"chat_id": "12345"}).status_code == 401
    assert client.post("/api/v1/alerts/telegram/config", json={"chat_id": "12345"}).status_code == 401
    assert client.post("/api/v1/alerts/whatsapp/send", json={"symbol": "TCS"}).status_code == 401

    # 3. Sandbox reset amount bounds enforced
    assert client.post("/api/v1/demat/reset?amount=-500").status_code == 400
    assert client.post("/api/v1/demat/reset?amount=9999999999").status_code == 400

    # 4. When OWNER_ACCOUNT_ID is unset, any authenticated (non-guest) user can use their own Demat;
    #    guests remain blocked.
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("OWNER_ACCOUNT_ID", raising=False)
    assert is_owner_account("some-user-id") is True
    assert is_owner_account("GUEST_ABC123") is False

    # 5. OrderPayload preserves idempotency_key
    p = OrderPayload(symbol="TCS", quantity=1, side="BUY", idempotency_key="client-retry-123")
    assert p.idempotency_key == "client-retry-123"

    # 6. Sandbox MARKET orders ignore spoofed price & block naked CNC short-sell
    eng = BrokerEngine()
    eng.supabase = None
    eng.market_data = MagicMock()
    eng.market_data.get_live_price.return_value = 500.0
    eng.market_data.get_stock_profile.return_value = {"name": "TCS Ltd"}
    acc = f"USER_{uuid.uuid4().hex[:8]}"

    order_res = eng.place_order({"symbol": "TCS", "quantity": 1, "side": "BUY", "order_type": "MARKET", "price": 0.01}, account_id=acc)
    assert order_res["order"]["price"] == 500.0

    with pytest.raises(ValueError, match="Insufficient holdings"):
        eng.place_order({"symbol": "INFY", "quantity": 5, "side": "SELL", "product": "CNC"}, account_id=acc)

    # 7. Invalid SL / Target direction rejected
    with pytest.raises(ValueError, match="Stop-loss"):
        eng.place_order({"symbol": "TCS", "quantity": 1, "side": "BUY", "sl_price": 600.0}, account_id=acc)
    with pytest.raises(ValueError, match="Target price"):
        eng.place_order({"symbol": "TCS", "quantity": 1, "side": "BUY", "target_price": 400.0}, account_id=acc)

    # 8. Daily loss limit blocks new BUY entries
    eng._daily_loss_limit_inr = 500.0
    sess = eng._get_or_create_session(acc)
    import datetime
    today_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sess["orders"].append({"mode": "SANDBOX", "timestamp": today_ts, "realized_pnl": -700.0})
    with pytest.raises(ValueError, match="Daily loss limit"):
        eng.place_order({"symbol": "TCS", "quantity": 1, "side": "BUY"}, account_id=acc)

    # 9. Angel One exit_position calls get_holdings() (not fetch_live_holdings)
    eng_live = BrokerEngine()
    eng_live.supabase = None
    eng_live._ensure_safety_state()
    acc_l = f"OWNER_{uuid.uuid4().hex[:8]}"
    sess_l = eng_live._get_or_create_session(acc_l)
    sess_l["active_mode"] = "LIVE_DEMAT"
    sess_l["broker_name"] = "AngelOne"
    mock_angel = MagicMock(spec=["get_holdings", "place_live_order"])
    mock_angel.get_holdings.return_value = [{"symbol": "TCS", "quantity": 2, "avg_buy_price": 400.0, "invested_value": 800.0}]
    mock_angel.place_live_order.return_value = {"order_id": "ANG_EXIT_1"}
    eng_live.get_adapter = MagicMock(return_value=mock_angel)
    eng_live.market_data = MagicMock()
    eng_live.market_data.get_live_price.return_value = 420.0
    with patch("core.services.market_data.is_nse_market_open", return_value=True):
        ex_res = eng_live.exit_position("TCS", account_id=acc_l)
    assert ex_res["success"] is True
    mock_angel.get_holdings.assert_called_once()
    mock_angel.place_live_order.assert_called_once()


def test_autotrader_persistent_fill_aware_exit_guard():
    from unittest.mock import patch, MagicMock
    from core.brokers.autotrader import AutoTraderEngine

    at = AutoTraderEngine()
    saved_store = {}
    mock_sb = MagicMock()
    mock_sb.is_active = True
    mock_sb.set_setting.side_effect = lambda k, v: saved_store.__setitem__(k, v)
    mock_sb.get_setting.side_effect = lambda k, default=None: saved_store.get(k, default)
    mock_sb.client.table.return_value.select.return_value.execute.return_value.data = []
    mock_sb.client.table.return_value.select.return_value.like.return_value.execute.side_effect = lambda: MagicMock(
        data=[{"key": k, "value": v} for k, v in saved_store.items() if k.startswith("managed_positions:")]
    )
    at.supabase = mock_sb

    acc = "owner-exit-test"
    # Register AMO_PENDING live buy (entries OFF: is_active=False!)
    at.register_position(
        symbol="MOTHERSON",
        quantity=1,
        entry_price=164.0,
        target_1=178.64,
        stop_loss=156.68,
        account_id=acc,
        auto_exit=True,
        pending_fill=True,
        order_id="ANG_ORD_99",
        product="CNC",
    )
    assert f"managed_positions:{acc}" in saved_store
    assert at.has_managed_auto_exits is True

    # Simulate restart hydration
    at2 = AutoTraderEngine()
    at2.supabase = mock_sb
    restored = at2.hydrate_active_accounts()
    assert restored == 1
    assert at2.managed_positions[acc]["MOTHERSON"]["pending_fill"] is True

    # 1. While still OPEN in orderBook -> must NOT exit even if LTP crosses Target 1!
    mock_angel = MagicMock()
    mock_angel.get_order_book.return_value = [{"orderid": "ANG_ORD_99", "status": "open"}]
    with patch("core.brokers.autotrader.is_nse_market_open", return_value=True), \
         patch("core.brokers.autotrader.broker_engine.get_portfolio_overview", return_value={"mode": "LIVE_DEMAT", "broker": "ANGELONE", "holdings": []}), \
         patch("core.brokers.autotrader.broker_engine.get_adapter", return_value=mock_angel), \
         patch("core.brokers.autotrader.broker_engine.place_order") as mock_place, \
         patch("core.brokers.autotrader.market_data_engine.get_live_price", return_value=180.0):
        at2._run_cycle_sync()
    mock_place.assert_not_called()
    assert at2.managed_positions[acc]["MOTHERSON"]["pending_fill"] is True

    # 2. Once orderBook reports COMPLETE -> flips pending_fill=False, attaches GTT/SL, and exits at Target 1!
    at2._last_fill_check_ts.clear()
    mock_angel.get_order_book.return_value = [{"orderid": "ANG_ORD_99", "status": "complete", "averageprice": "163.50"}]
    mock_angel.place_gtt_oco.return_value = {"gtt_id": "GTT_99", "type": "OCO", "status": "ACTIVE"}
    with patch("core.brokers.autotrader.is_nse_market_open", return_value=True), \
         patch("core.brokers.autotrader.broker_engine.get_portfolio_overview", return_value={"mode": "LIVE_DEMAT", "broker": "ANGELONE", "holdings": []}), \
         patch("core.brokers.autotrader.broker_engine.get_adapter", return_value=mock_angel), \
         patch("core.brokers.autotrader.broker_engine.place_order") as mock_place, \
         patch("core.brokers.autotrader.market_data_engine.get_live_price", return_value=180.0):
        events = at2._run_cycle_sync()
    mock_angel.place_gtt_oco.assert_called_once()
    mock_place.assert_called_once()
    assert mock_place.call_args[0][0]["side"] == "SELL"
    assert len(events) == 1
    assert "MOTHERSON" not in at2.managed_positions[acc]


def test_angel_holdings_and_market_data_strip_eq_suffix():
    from unittest.mock import MagicMock, patch
    from core.brokers.angel import AngelAdapter
    from core.services.market_data import MarketDataEngine

    assert MarketDataEngine._normalize_nse_symbol("MOTHERSON-EQ") == "MOTHERSON"
    assert MarketDataEngine._normalize_nse_symbol("INFY-BE") == "INFY"
    assert MarketDataEngine._normalize_nse_symbol("tcs.ns") == "TCS"

    adapter = AngelAdapter(api_key="k", client_code="c", pin="p", totp_secret="JBSWY3DPEHPK3PXP")
    mock_client = MagicMock()
    mock_client.holding.return_value = {
        "status": True,
        "data": [{
            "tradingsymbol": "MOTHERSON-EQ",
            "totalqty": 1,
            "averageprice": 163.99,
            "ltp": 166.97,
            "producttype": "CNC",
        }],
    }
    with patch.object(adapter, "get_client", return_value=mock_client):
        holdings = adapter.get_holdings(force_refresh=True)
    assert holdings[0]["symbol"] == "MOTHERSON"
    assert holdings[0]["tradingsymbol"] == "MOTHERSON-EQ"


def test_autotrader_holdings_fallback_self_heal_and_cancel_gtt():
    from unittest.mock import MagicMock, patch
    from core.brokers.autotrader import AutoTraderEngine

    at = AutoTraderEngine()
    at.supabase = None
    acc = "owner-heal-test"
    # Prior-day pending_fill=True order no longer in today's orderBook, already settled in holdings as MOTHERSON-EQ
    at.register_position(
        symbol="MOTHERSON",
        quantity=1,
        entry_price=164.0,
        target_1=178.64,
        stop_loss=156.68,
        account_id=acc,
        auto_exit=True,
        pending_fill=True,
        order_id="OLD_DAY_OID",
        product="CNC",
    )
    at.managed_positions[acc]["MOTHERSON"]["entry_time"] = "2026-12-26 00:45:02"

    mock_angel = MagicMock()
    mock_angel.get_order_book.return_value = []  # Rolled off orderBook
    mock_angel.place_gtt_oco.return_value = {"gtt_id": "GTT_HEALED", "type": "OCO", "status": "ACTIVE"}

    with patch("core.brokers.autotrader.is_nse_market_open", return_value=True), \
         patch("core.brokers.autotrader.broker_engine.get_portfolio_overview", return_value={
             "mode": "LIVE_DEMAT",
             "broker": "ANGELONE",
             "holdings": [{"symbol": "MOTHERSON-EQ", "quantity": 1, "avg_buy_price": 163.99}],
         }), \
         patch("core.brokers.autotrader.broker_engine.get_adapter", return_value=mock_angel), \
         patch("core.brokers.autotrader.broker_engine.place_order") as mock_place, \
         patch("core.brokers.autotrader.market_data_engine.get_live_price", return_value=168.0):
        at._run_cycle_sync()

    assert at.managed_positions[acc]["MOTHERSON"]["pending_fill"] is False
    assert at.managed_positions[acc]["MOTHERSON"]["entry_price"] == 163.99
    assert at.managed_positions[acc]["MOTHERSON"]["gtt_id"] == "GTT_HEALED"
    mock_angel.place_gtt_oco.assert_called_once()
    mock_place.assert_not_called()

    # Now price hits Target 1 -> cancels stale GTT before placing market SELL
    with patch("core.brokers.autotrader.is_nse_market_open", return_value=True), \
         patch("core.brokers.autotrader.broker_engine.get_portfolio_overview", return_value={
             "mode": "LIVE_DEMAT",
             "broker": "ANGELONE",
             "holdings": [{"symbol": "MOTHERSON", "quantity": 1, "avg_buy_price": 163.99}],
         }), \
         patch("core.brokers.autotrader.broker_engine.get_adapter", return_value=mock_angel), \
         patch("core.brokers.autotrader.broker_engine.place_order") as mock_place, \
         patch("core.brokers.autotrader.market_data_engine.get_live_price", return_value=179.0):
        events = at._run_cycle_sync()

    mock_angel.cancel_gtt_rule.assert_called_once_with("GTT_HEALED", "MOTHERSON")
    mock_place.assert_called_once()
    assert len(events) == 1


def test_angel_market_depth_and_broker_aware_endpoint():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient
    from core.brokers.angel import AngelAdapter
    from core.brokers import broker_engine
    from core.main import app
    from core.services.auth_service import get_current_user_id

    adapter = AngelAdapter(api_key="k", client_code="c", pin="p", totp_secret="JBSWY3DPEHPK3PXP")
    mock_client = MagicMock()
    mock_client.getMarketData.return_value = {
        "status": True,
        "message": "SUCCESS",
        "data": {
            "fetched": [{
                "tradingSymbol": "MOTHERSON-EQ",
                "ltp": 166.62,
                "open": 165.0,
                "high": 168.0,
                "low": 164.5,
                "close": 165.4,
                "avgPrice": 166.1,
                "tradeVolume": 123456,
                "netChange": 1.22,
                "percentChange": 0.74,
                "upperCircuit": 182.0,
                "lowerCircuit": 149.0,
                "totBuyQuan": 5000,
                "totSellQuan": 4000,
                "exchFeedTime": "29-Dec-2026 11:20:00",
                "depth": {
                    "buy": [
                        {"price": 166.50, "quantity": 100, "orders": 3},
                        {"price": 166.60, "quantity": 250, "orders": 5},
                    ],
                    "sell": [
                        {"price": 166.70, "quantity": 150, "orders": 4},
                        {"price": 166.65, "quantity": 80, "orders": 2},
                    ],
                },
            }],
        },
    }

    with patch.object(adapter, "_resolve_symbol_token", return_value=("MOTHERSON-EQ", "4204")), \
         patch.object(adapter, "get_client", return_value=mock_client), \
         patch("core.services.market_data.is_nse_market_open", return_value=True):
        first = adapter.get_market_depth("MOTHERSON-EQ")
        second = adapter.get_market_depth("MOTHERSON")

    assert first["available"] is True
    assert first["symbol"] == "MOTHERSON"
    assert first["bids"][0]["price"] == 166.60  # Sorted descending
    assert first["asks"][0]["price"] == 166.65  # Sorted ascending
    assert second["cached"] is True
    mock_client.getMarketData.assert_called_once_with("FULL", {"NSE": ["4204"]})

    # Verify broker-aware endpoint across Sandbox, Angel One, and Groww
    old_sb = broker_engine.supabase
    broker_engine.supabase = None
    client = TestClient(app)
    app.dependency_overrides[get_current_user_id] = lambda: "USER-DEPTH-TEST"
    try:
        # 1. Sandbox
        broker_engine._sessions["USER-DEPTH-TEST"] = {
            "account_id": "USER-DEPTH-TEST",
            "active_mode": "SANDBOX",
            "broker_name": "Pulse91 Sandbox Broker",
            "holdings": [],
            "positions": [],
            "orders": [],
            "gtt_triggers": [],
        }
        r_sb = client.get("/api/v1/demat/depth/MOTHERSON")
        assert r_sb.status_code == 200
        j_sb = r_sb.json()
        assert j_sb["available"] is False
        assert j_sb["broker"] == "SANDBOX"

        # 2. Live Angel One
        broker_engine._sessions["USER-DEPTH-TEST"]["active_mode"] = "LIVE_DEMAT"
        broker_engine._sessions["USER-DEPTH-TEST"]["broker_name"] = "AngelOne"
        with patch.object(broker_engine, "get_adapter", return_value=adapter):
            r_ag = client.get("/api/v1/demat/depth/MOTHERSON")
        assert r_ag.status_code == 200
        j_ag = r_ag.json()
        assert j_ag["available"] is True
        assert j_ag["broker"] == "AngelOne"
        assert len(j_ag["bids"]) == 2
        assert len(j_ag["asks"]) == 2

        # 3. Live Groww (not wired yet -> honest message)
        broker_engine._sessions["USER-DEPTH-TEST"]["broker_name"] = "Groww"
        r_gw = client.get("/api/v1/demat/depth/MOTHERSON")
        assert r_gw.status_code == 200
        j_gw = r_gw.json()
        assert j_gw["available"] is False
        assert j_gw["broker"] == "Groww"
        assert "Groww" in j_gw["reason"]
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)
        broker_engine._sessions.pop("USER-DEPTH-TEST", None)
        broker_engine.supabase = old_sb


def test_edis_sl_rejection_does_not_trip_kill_switch_and_reset_endpoint():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient
    from core.brokers import broker_engine, autotrader_engine
    from core.main import app
    from core.services.auth_service import get_current_user_id

    acc = "USER-KS-TEST"
    old_sb = broker_engine.supabase
    fake_settings = {}

    class _FakeSB:
        is_active = True

        def get_setting(self, k, default=None):
            return fake_settings.get(k, default)

        def set_setting(self, k, v):
            fake_settings[k] = v
            return True

        def add_order_audit_log(self, **kwargs):
            return True

        def count_unreconciled_orders(self, account_id=None):
            return 0

        def save_order(self, *args, **kwargs):
            return True

        def save_portfolio(self, *args, **kwargs):
            return True

        def delete_holding(self, *args, **kwargs):
            return True

        def save_holding(self, *args, **kwargs):
            return True

        def reserve_order_intent(self, *args, **kwargs):
            return True

        def update_order_status(self, *args, **kwargs):
            return True

    broker_engine.supabase = _FakeSB()
    broker_engine._ensure_safety_state()
    broker_engine._kill_switch_accounts.pop(acc, None)
    broker_engine._sessions[acc] = {
        "account_id": acc,
        "active_mode": "LIVE_DEMAT",
        "broker_name": "AngelOne",
        "available_cash": 10000.0,
        "holdings": [{"symbol": "MOTHERSON", "quantity": 1, "avg_buy_price": 164.0, "invested_value": 164.0}],
        "positions": [],
        "orders": [],
        "gtt_triggers": [],
    }
    mock_angel = MagicMock()
    mock_angel.place_sl_order.side_effect = RuntimeError(
        "Angel One rejected order (AB1007): You have not authorised this transaction via EDIS."
    )

    try:
        # 1. eDIS SL rejection returns EDIS_REQUIRED, does NOT place compensating sell, does NOT trip kill switch
        with patch.object(broker_engine, "get_adapter", return_value=mock_angel):
            sl_id, status = broker_engine._attach_sl_with_retry(
                broker_engine._sessions[acc],
                "MOTHERSON",
                1,
                156.68,
                "CNC",
                "OID_EDIS",
                "IDEM_EDIS",
                "p91_edis",
            )
        assert sl_id is None
        assert status == "EDIS_REQUIRED"
        mock_angel.place_sl_order.assert_called_once()
        mock_angel.place_live_order.assert_not_called()
        assert broker_engine.is_kill_switch_active(acc) is False

        # 2. Real kill switch persists via settings (not silently ignored user_preferences),
        #    blocks BUY, allows manual exit, surfaces in autotrader/status, and resets via API endpoint
        broker_engine.trip_kill_switch(acc, "Test SL failure")
        assert fake_settings[f"kill_switch:{acc}"]["active"] is True

        # Simulate server restart (clear RAM cache) -> still active from Supabase settings!
        broker_engine._kill_switch_accounts.pop(acc, None)
        assert broker_engine.is_kill_switch_active(acc) is True

        st = autotrader_engine.get_status(account_id=acc)
        assert st["kill_switch_active"] is True
        assert "Test SL failure" in st["kill_switch_reason"]

        # New BUY blocked
        import pytest
        with pytest.raises(ValueError, match="kill switch"):
            broker_engine._place_order_locked({"symbol": "INFY", "side": "BUY", "quantity": 1, "product": "CNC"}, account_id=acc)

        # Manual exit is NOT blocked by kill switch (mocked live exit during market hours)
        with patch("core.services.market_data.is_nse_market_open", return_value=True), \
             patch.object(broker_engine.market_data, "get_live_price", return_value=168.0), \
             patch.object(broker_engine, "get_adapter", return_value=mock_angel):
            mock_angel.place_live_order.return_value = {"order_id": "SELL_OK"}
            exit_res = broker_engine._exit_position_locked("MOTHERSON", account_id=acc)
            assert exit_res["success"] is True

        # Reset via API endpoint
        client = TestClient(app)
        app.dependency_overrides[get_current_user_id] = lambda: acc
        with patch("core.routers.trade_router.require_owner_for_live"):
            r = client.post("/api/v1/trade/kill-switch/reset")
        assert r.status_code == 200
        assert r.json()["active"] is False
        assert r.json()["status"]["kill_switch_active"] is False
        assert fake_settings[f"kill_switch:{acc}"]["active"] is False
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)
        broker_engine._kill_switch_accounts.pop(acc, None)
        broker_engine._sessions.pop(acc, None)
        broker_engine.supabase = old_sb


def test_angel_scrip_consent_and_ab4036_sl_does_not_trip_kill_switch():
    from unittest.mock import MagicMock, patch
    from core.brokers.angel import AngelAdapter
    from core.brokers import broker_engine

    adapter = AngelAdapter(api_key="k", client_code="c", pin="p", totp_secret="JBSWY3DPEHPK3PXP")
    mock_client = MagicMock()
    mock_client.placeOrderFullResponse.return_value = {"status": True, "data": {"orderid": "ORD123"}}

    with patch.object(adapter, "_resolve_symbol_token", return_value=("BHEL-EQ", "438")), \
         patch.object(adapter, "get_client", return_value=mock_client):
        adapter.place_live_order({"symbol": "BHEL", "quantity": 1, "side": "BUY", "product": "CNC", "order_type": "MARKET"})
        params_default = mock_client.placeOrderFullResponse.call_args[0][0]
        assert "scripconsent" not in params_default

        adapter.place_live_order({"symbol": "BHEL", "quantity": 1, "side": "BUY", "product": "CNC", "order_type": "MARKET", "scrip_consent": True})
        params_consent = mock_client.placeOrderFullResponse.call_args[0][0]
        assert params_consent["scripconsent"] == "yes"

        # Verify tick-size rounding (₹0.05) on SL and disclosedqty=0 on GTT OCO/Single
        adapter.place_sl_order({"symbol": "BHEL", "quantity": 1, "trigger_price": 156.68, "product": "CNC"})
        sl_params = mock_client.placeOrderFullResponse.call_args[0][0]
        assert sl_params["triggerprice"] == "156.7"
        assert sl_params["price"] == "155.9"

        mock_client.gttCreateRule.return_value = 98765
        adapter.place_gtt_oco("BHEL", 1, target_price=178.64, sl_price=156.68, product="CNC")
        gtt_params = mock_client.gttCreateRule.call_args[0][0]
        assert gtt_params["disclosedqty"] == 0
        assert "disqty" not in gtt_params
        assert gtt_params["triggerprice"] == 178.65
        assert gtt_params["stoplosstriggerprice"] == 156.7

    # AB4036 on SL attachment returns CONSENT_REQUIRED and does NOT trip kill switch
    acc = "USER-AB4036-TEST"
    old_sb = broker_engine.supabase
    broker_engine.supabase = None
    broker_engine._ensure_safety_state()
    broker_engine._kill_switch_accounts.pop(acc, None)
    sess = {"account_id": acc, "active_mode": "LIVE_DEMAT", "broker_name": "AngelOne"}
    mock_angel = MagicMock()
    mock_angel.place_sl_order.side_effect = RuntimeError(
        "Angel One rejected order (AB4036): The order cannot be processed as the token is categorised under cautionary listings by the exchange."
    )
    try:
        with patch.object(broker_engine, "get_adapter", return_value=mock_angel):
            sl_id, status = broker_engine._attach_sl_with_retry(
                sess, "BHEL", 1, 435.0, "CNC", "OID1", "IDEM1", "p91_t"
            )
        assert sl_id is None
        assert status == "CONSENT_REQUIRED"
        mock_angel.place_live_order.assert_not_called()
        assert broker_engine.is_kill_switch_active(acc) is False
    finally:
        broker_engine._kill_switch_accounts.pop(acc, None)
        broker_engine.supabase = old_sb



