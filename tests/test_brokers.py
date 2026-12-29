from unittest.mock import patch


def _fake_stock_profile(symbol: str, include_live_fundamentals: bool = True):
    sym = str(symbol).upper().replace("-EQ", "")
    prices = {"BEL": 295.0, "TATASTEEL": 148.5, "HAL": 4200.0}
    return {
        "symbol": sym,
        "name": f"{sym} Ltd",
        "sector": "NSE Equity",
        "ltp": prices.get(sym, 100.0),
    }


def _fake_live_price(symbol: str, fallback_price=None):
    sym = str(symbol).upper().replace("-EQ", "")
    prices = {"BEL": 295.0, "TATASTEEL": 148.5, "HAL": 4200.0}
    return prices.get(sym, fallback_price or 100.0)


def _fake_eval(symbol: str):
    sym = str(symbol).upper()
    return {
        "symbol": sym,
        "company_name": f"{sym} Ltd",
        "sector": "Defence",
        "ltp": 4200.0,
        "confluence_score": 82.0,
        "verdict": "STRONG BUY",
        "horizon_name": "SWING_RUN",
        "trade_plan": {
            "entry_range": "₹4,180 - ₹4,220",
            "stop_loss_price": 4050.0,
            "stop_loss_pct": 3.57,
            "target_1_price": 4500.0,
            "target_1_pct": 7.14,
            "target_2_price": 4680.0,
            "target_2_pct": 11.43,
            "risk_reward_ratio": "1 : 2.0 / 3.2",
        },
        "pillars": {
            "pillar_1_market_regime": {"details": {"nifty_trend": "BULLISH"}},
            "pillar_2_sector_momentum": {"details": {"summary": "Leading"}},
            "pillar_3_technical_structure": {"details": {"volume_surge": "1.5x"}},
            "pillar_4_institutional_footprint": {"details": {"delivery_percentage": "52.0%"}},
        },
    }


def test_demat_portfolio(client):
    res = client.get("/api/v1/demat/overview")
    assert res.status_code == 200
    portfolio = res.json()["portfolio"]
    assert portfolio["mode"] in ["SANDBOX", "LIVE_DEMAT"]
    assert portfolio["available_cash"] >= 0
    assert isinstance(portfolio["holdings"], list)

def test_order_execution_and_exit(client):
    from core.brokers import broker_engine

    with patch.object(broker_engine, "supabase", None), \
         patch.object(broker_engine.market_data, "get_stock_profile", side_effect=_fake_stock_profile), \
         patch.object(broker_engine.market_data, "get_live_price", side_effect=_fake_live_price), \
         patch("core.routers.trade_router.confluence_engine.evaluate_stock", side_effect=_fake_eval):
        client.post("/api/v1/demat/mode", json={"mode": "SANDBOX", "broker": "Pulse91 Sandbox", "account_id": "PULSE91-TEST"})

        # 1. Place a test LIMIT buy order (explicit price avoids drift vs live MARKET LTP)
        buy_payload = {
            "symbol": "BEL",
            "quantity": 10,
            "side": "BUY",
            "product": "CNC",
            "order_type": "LIMIT",
            "price": 295.0,
            "sl_price": 285.0,
            "target_price": 315.0
        }
        buy_res = client.post("/api/v1/trade/order", json=buy_payload)
        assert buy_res.status_code == 200

        # 2. Place an intraday MIS LIMIT order (calibrated to ₹10k sandbox capital)
        mis_payload = {
            "symbol": "TATASTEEL",
            "quantity": 10,
            "side": "BUY",
            "product": "MIS",
            "order_type": "LIMIT",
            "price": 148.5,
            "sl_price": 145.0,
            "target_price": 155.0
        }
        mis_res = client.post("/api/v1/trade/order", json=mis_payload)
        assert mis_res.status_code == 200

        # 3. Square off MIS position
        exit_res = client.post("/api/v1/trade/exit", json={"symbol": "TATASTEEL"})
        assert exit_res.status_code == 200

def test_whatsapp_alert_format_and_dispatch(client):
    from core.main import app
    from core.services.auth_service import get_current_user_id

    with patch("core.routers.alerts_router.confluence_engine.evaluate_stock", side_effect=_fake_eval):
        res = client.post("/api/v1/alerts/whatsapp/format?symbol=HAL")
        assert res.status_code == 200
        msg = res.json()["formatted_message"]
        assert "PULSE91 DALAL STREET ALERT" in msg
        assert "HAL" in msg

        # Guests must be blocked from dispatching arbitrary outbound alerts
        guest_send = client.post("/api/v1/alerts/whatsapp/send", json={"symbol": "HAL", "phone_number": "+919876543210"})
        assert guest_send.status_code == 401

        # Authenticated user succeeds
        app.dependency_overrides[get_current_user_id] = lambda: "AUTH_TEST_USER"
        try:
            send_res = client.post("/api/v1/alerts/whatsapp/send", json={"symbol": "HAL", "phone_number": "+919876543210"})
            assert send_res.status_code == 200
            assert send_res.json()["success"] is True
        finally:
            app.dependency_overrides.pop(get_current_user_id, None)

def test_multi_tenant_user_isolation(client):
    from core.brokers import broker_engine

    with patch.object(broker_engine, "supabase", None), \
         patch.object(broker_engine.market_data, "get_stock_profile", side_effect=_fake_stock_profile), \
         patch.object(broker_engine.market_data, "get_live_price", side_effect=_fake_live_price):
        # 1. Reset Sandbox for two separate users
        broker_engine.reset_sandbox(10000.0, account_id="USER-ALICE")
        broker_engine.reset_sandbox(10000.0, account_id="USER-BOB")

        # 2. Alice buys BEL (LIMIT so test checks deterministic ledger math)
        alice_order = {
            "symbol": "BEL",
            "quantity": 5,
            "side": "BUY",
            "product": "CNC",
            "order_type": "LIMIT",
            "price": 295.0
        }
        broker_engine.place_order(alice_order, account_id="USER-ALICE")

        # 3. Bob buys TATASTEEL (LIMIT so test checks deterministic ledger math)
        bob_order = {
            "symbol": "TATASTEEL",
            "quantity": 10,
            "side": "BUY",
            "product": "CNC",
            "order_type": "LIMIT",
            "price": 148.5
        }
        broker_engine.place_order(bob_order, account_id="USER-BOB")

        # 4. Verify Alice has BEL, Bob has TATASTEEL, and NO crossover
        alice_port = broker_engine.get_portfolio_overview(account_id="USER-ALICE")
        bob_port = broker_engine.get_portfolio_overview(account_id="USER-BOB")

        alice_symbols = [h["symbol"] for h in alice_port["holdings"]]
        bob_symbols = [h["symbol"] for h in bob_port["holdings"]]

        assert "BEL" in alice_symbols
        assert "TATASTEEL" not in alice_symbols

        assert "TATASTEEL" in bob_symbols
        assert "BEL" not in bob_symbols

        # 5. Verify isolated cash ledgers
        assert alice_port["available_cash"] == 10000.0 - (295.0 * 5)
        assert bob_port["available_cash"] == 10000.0 - (148.5 * 10)

def test_guest_broker_connect_forbidden(client):
    # Guest user attempts to connect live broker -> Must return HTTP 401
    res = client.post("/api/v1/demat/connect", json={"broker": "GROWW", "api_key": "k", "api_secret": "s"}, headers={"X-Guest-ID": "GUEST_TEST_99"})
    assert res.status_code == 401
    assert "Authentication required" in res.json()["detail"]


