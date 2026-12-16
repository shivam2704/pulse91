"""
pulse91/backend/main.py
Pulse91 - Dalal Street Intelligent Quant Terminal & Demat Gateway Server
"""

import asyncio
import json
import datetime
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .routers.scanner_router import router as scanner_router
from .routers.demat_router import router as demat_router
from .routers.trade_router import router as trade_router
from .routers.alerts_router import router as alerts_router
from .routers.watchlist_router import router as watchlist_router
from .services import market_data_engine
from .brokers import broker_engine, autotrader_engine

_is_prod = os.getenv("ENV", "").lower() == "production"
_MAX_WS_CLIENTS = 100
_RATE_BUCKETS: dict[str, deque] = defaultdict(deque)
_RATE_LIMITED_PREFIXES = (
    "/api/v1/scan/index",
    "/api/v1/scan/monday-top15",
    "/api/v1/scan/explain",
    "/api/v1/scan/ipos/analyze-open",
    "/api/v1/demat/connect",
    "/api/v1/alerts/test",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from .services.migrations import run_migrations
    from .services.ipo_service import ipo_tracker_service
    await asyncio.to_thread(run_migrations)
    tasks = [
        asyncio.create_task(asyncio.to_thread(market_data_engine.sync_live_indices)),
        asyncio.create_task(asyncio.to_thread(ipo_tracker_service.warm_full_1y_cache)),
        asyncio.create_task(autotrader_background_worker()),
        asyncio.create_task(watchlist_alert_worker()),
        asyncio.create_task(market_broadcaster_worker()),
    ]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


app = FastAPI(
    title="Pulse91 Dalal Street Quant Terminal",
    description="Institutional-grade stock selection, 5-Pillar Confluence Engine, and Demat Gateway for NSE/BSE",
    version="1.0.0",
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
    lifespan=lifespan,
)

# Bandwidth Saver: Automatically compress all JSON payloads > 500 bytes by ~80%
app.add_middleware(GZipMiddleware, minimum_size=500)

_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:8000,http://127.0.0.1:5173,http://127.0.0.1:8000")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins if _is_prod else ["http://localhost:5173", "http://localhost:8000", "http://127.0.0.1:5173", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Guest-ID"],
)

import uuid
from fastapi import Request

@app.middleware("http")
async def dynamic_guest_session_middleware(request: Request, call_next):
    """
    Guarantees every request has a unique guest identity with zero static fallbacks.
    If no cookie or header is present (e.g., user deleted cookies), generates a brand
    new guest ID and automatically attaches Set-Cookie to the HTTP response.
    """
    path = request.url.path
    if any(path.startswith(p) for p in _RATE_LIMITED_PREFIXES):
        client_ip = (request.client.host if request.client else "unknown")
        now_ts = time.time()
        bucket = _RATE_BUCKETS[f"{client_ip}:{path}"]
        while bucket and (now_ts - bucket[0]) > 60.0:
            bucket.popleft()
        if len(bucket) >= 30:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please wait a moment."})
        bucket.append(now_ts)

    existing_cookie = request.cookies.get("pulse91_guest_id")
    existing_header = request.headers.get("X-Guest-ID")
    auth_header = request.headers.get("Authorization")

    needs_new_cookie = False
    guest_id = None

    if not auth_header:
        from .services.auth_service import verify_guest_id, sign_guest_id
        candidate = existing_header or existing_cookie
        verified = verify_guest_id(candidate)
        if verified:
            guest_id = verified
        else:
            guest_id = sign_guest_id()
            needs_new_cookie = True
        request.state.guest_id = guest_id

    response = await call_next(request)

    if needs_new_cookie and guest_id:
        response.set_cookie(
            key="pulse91_guest_id",
            value=guest_id,
            max_age=1800,
            path="/",
            samesite="lax",
            httponly=True,
            secure=_is_prod,
        )

    return response

from fastapi.staticfiles import StaticFiles
import os

# Include Routers
app.include_router(scanner_router)
app.include_router(demat_router)
app.include_router(trade_router)
app.include_router(alerts_router)
app.include_router(watchlist_router)


@app.get("/health")
@app.get("/api/v1/health")
def health_check():
    regime = market_data_engine.get_market_regime()
    return {
        "status": "ONLINE",
        "service": "Pulse91 Core Engine",
        "market": "NSE / BSE Live Simulator",
        "nifty_50": regime["nifty_ltp"],
        "regime": regime["regime_status"],
        "broker_mode": "SANDBOX",
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST")
    }

# Active WebSocket Connections Pool
connected_clients = set()

async def autotrader_background_worker():
    """
    Runs in background, checking entry and exit conditions when autotrader is active.
    """
    while True:
        try:
            if autotrader_engine.is_active:
                await autotrader_engine.run_cycle()
        except Exception as e:
            print("AutoTrader background cycle error:", e)
        await asyncio.sleep(4.0)

async def watchlist_alert_worker():
    """
    Independent 5-minute worker:
    1. Performs once-daily pre-market (08:15-09:10 IST) refresh of NSE index constituents & equity master.
    2. Checks starred watchlist triggers (Pivot Breakout & Confluence >= 80) during NSE market hours.
    """
    from .services.watchlist_service import watchlist_service
    from .services.ipo_service import ipo_tracker_service
    last_premarket_date = None
    ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

    while True:
        try:
            now_ist = datetime.datetime.now(ist_tz)
            today_str = now_ist.date().isoformat()
            if (
                now_ist.weekday() < 5
                and datetime.time(8, 15) <= now_ist.time() <= datetime.time(9, 10)
                and last_premarket_date != today_str
            ):
                last_premarket_date = today_str
                await asyncio.to_thread(market_data_engine.sync_live_indices, True)
                await asyncio.to_thread(ipo_tracker_service.fetch_recent_listings, 36500, True)

            await asyncio.to_thread(watchlist_service.evaluate_watchlist_alerts)
        except Exception as e:
            print("Watchlist alert worker note:", e)
        await asyncio.sleep(300.0)


_latest_ws_payload_text: str | None = None


def _build_ws_market_payload(regime: dict) -> dict:
    return {
        "nifty_50": regime["nifty_ltp"],
        "nifty_change_pct": regime["nifty_change_pct"],
        "sensex_ltp": regime.get("sensex_ltp"),
        "sensex_change_pct": regime.get("sensex_change_pct"),
        "india_vix": regime.get("india_vix"),
        "india_vix_change_pct": regime.get("india_vix_change_pct"),
        "regime": regime["regime_status"],
        "fii_dii_cr": regime["fii_dii_net_flow_cr"],
        "fii_cr": regime.get("fii_cr"),
        "dii_cr": regime.get("dii_cr"),
        "fii_dii_date": regime.get("fii_dii_date"),
        "is_market_open": regime.get("is_market_open", False),
        "session_status": regime.get("session_status", "MARKET CLOSED"),
    }


async def market_broadcaster_worker():
    """Single shared market regime broadcaster fanning out to all connected /ws clients."""
    global _latest_ws_payload_text
    last_market_json = None
    while True:
        sleep_secs = 60.0
        try:
            if connected_clients:
                regime = await asyncio.to_thread(market_data_engine.get_market_regime)
                sleep_secs = 15.0 if regime.get("is_market_open") else 60.0
                market_payload = _build_ws_market_payload(regime)
                market_json = json.dumps(market_payload, sort_keys=True)
                if market_json != last_market_json or _latest_ws_payload_text is None:
                    last_market_json = market_json
                    _latest_ws_payload_text = json.dumps({
                        "type": "TICK_UPDATE",
                        "timestamp": datetime.datetime.now().strftime("%H:%M:%S IST"),
                        "market": market_payload,
                    })
                    stale = []
                    for ws in list(connected_clients):
                        try:
                            await ws.send_text(_latest_ws_payload_text)
                        except Exception:
                            stale.append(ws)
                    for ws in stale:
                        connected_clients.discard(ws)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(sleep_secs)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    if len(connected_clients) >= _MAX_WS_CLIENTS:
        await websocket.close(code=1013)
        return
    await websocket.accept()
    connected_clients.add(websocket)
    try:
        if _latest_ws_payload_text:
            await websocket.send_text(_latest_ws_payload_text)
        else:
            regime = await asyncio.to_thread(market_data_engine.get_market_regime)
            initial_text = json.dumps({
                "type": "TICK_UPDATE",
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S IST"),
                "market": _build_ws_market_payload(regime),
            })
            await websocket.send_text(initial_text)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connected_clients.discard(websocket)
    except Exception:
        connected_clients.discard(websocket)

class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        if path.startswith("assets/") and resp.status_code == 200:
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path in ("", "index.html") and resp.status_code == 200:
            resp.headers["Cache-Control"] = "no-cache"
        return resp


# Mount Terminal static build if present (MUST BE AT THE END OF APP ROUTING)
terminal_dist = os.path.join(os.path.dirname(__file__), "..", "terminal", "dist")
if os.path.exists(terminal_dist):
    app.mount("/", CachedStaticFiles(directory=terminal_dist, html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("pulse91.core.main:app", host="0.0.0.0", port=8000, reload=True)
