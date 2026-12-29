"""
pulse91/backend/main.py
Pulse91 - Dalal Street Intelligent Quant Terminal & Demat Gateway Server
"""

import asyncio
import hmac
import json
import datetime
import os
import platform
import resource
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .routers.scanner_router import router as scanner_router
from .routers.demat_router import router as demat_router
from .routers.trade_router import router as trade_router
from .routers.alerts_router import router as alerts_router
from .routers.watchlist_router import router as watchlist_router
from .services import market_data_engine, supabase_service
from .brokers import broker_engine, autotrader_engine

_IST = ZoneInfo("Asia/Kolkata")
_worker_heartbeats: dict[str, float] = {}
_worker_tasks: dict[str, asyncio.Task] = {}
_last_premarket_sync_date: str | None = None


def _get_client_ip(request: Request) -> str:
    """Extracts the rightmost X-Forwarded-For IP appended by Render's trusted edge proxy."""
    xff = request.headers.get("X-Forwarded-For") or request.headers.get("x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else "unknown"


def _get_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = (1024 * 1024) if platform.system() == "Darwin" else 1024
    return round(usage / divisor, 2)


async def _run_premarket_sync_if_needed() -> bool:
    """Runs once-daily pre-market (08:15-09:10 IST) sync with Supabase restart-safe marker."""
    global _last_premarket_sync_date
    now_ist = datetime.datetime.now(_IST)
    today_str = now_ist.date().isoformat()
    if not (now_ist.weekday() < 5 and datetime.time(8, 15) <= now_ist.time() <= datetime.time(9, 10)):
        return False
    if _last_premarket_sync_date == today_str:
        return False
    if supabase_service.is_active:
        cached = supabase_service.get_market_cache("last_premarket_sync_date")
        if isinstance(cached, dict) and cached.get("date") == today_str:
            _last_premarket_sync_date = today_str
            return False

    from .services.ipo_service import ipo_tracker_service
    _last_premarket_sync_date = today_str
    if supabase_service.is_active:
        supabase_service.set_market_cache("last_premarket_sync_date", {"date": today_str})
    await asyncio.to_thread(market_data_engine.sync_live_indices, True)
    await asyncio.to_thread(ipo_tracker_service.fetch_recent_listings, 36500, True)
    ipo_tracker_service.trigger_background_scan_if_new_week()
    return True

_is_prod = os.getenv("ENV", "").lower() == "production"
_MAX_WS_CLIENTS = 100
_RATE_BUCKETS: dict[str, deque] = defaultdict(deque)
_RATE_LIMITED_PREFIXES = (
    "/api/v1/scan/index",
    "/api/v1/scan/monday-top15",
    "/api/v1/scan/stock/",
    "/api/v1/scan/ipos",
    "/api/v1/scan/candles/",
    "/api/v1/scan/shareholding/",
    "/api/v1/scan/explain",
    "/api/v1/scan/market-brief",
    "/api/v1/scan/ipos/analyze",
    "/api/v1/demat/connect",
    "/api/v1/demat/depth/",
    "/api/v1/trade/order",
    "/api/v1/trade/exit",
    "/api/v1/alerts/test",
    "/api/v1/alerts/telegram/test",
    "/api/v1/alerts/telegram/detect",
    "/api/v1/alerts/whatsapp/send",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from .services.migrations import run_migrations
    from .services.ipo_service import ipo_tracker_service
    await asyncio.to_thread(run_migrations)
    await asyncio.to_thread(broker_engine.reconcile_pending_orders)
    await asyncio.to_thread(autotrader_engine.hydrate_active_accounts)
    _worker_tasks["autotrader"] = asyncio.create_task(autotrader_background_worker())
    _worker_tasks["watchlist"] = asyncio.create_task(watchlist_alert_worker())
    _worker_tasks["broadcaster"] = asyncio.create_task(market_broadcaster_worker())
    async def _delayed_startup_warm():
        await asyncio.sleep(5.0)
        await asyncio.to_thread(market_data_engine.sync_live_indices)

    tasks = [
        asyncio.create_task(_delayed_startup_warm()),
        *_worker_tasks.values(),
    ]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


import logging
from motifer import FastApiLogFactory

app = FastAPI(
    title="Pulse91 Dalal Street Quant Terminal",
    description="Institutional-grade stock selection, 5-Pillar Confluence Engine, and Demat Gateway for NSE/BSE",
    version="1.0.0",
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
    lifespan=lifespan,
)

# Structured request/response & child-logger tracing via motifer (inherits across pulse91.* loggers)
_motifer_factory = FastApiLogFactory(
    service="pulse91",
    log_level=logging.INFO,
    server=app,
)
logger = _motifer_factory.initialize()

class _MotiferChildDefaultsFilter(logging.Filter):
    """Ensures propagated child loggers (pulse91.*) always carry motifer template fields."""
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "log_type"):
            record.log_type = "service"
        if not hasattr(record, "request_id"):
            record.request_id = "-"
        if not hasattr(record, "service"):
            record.service = "pulse91"
        return True

_child_filter = _MotiferChildDefaultsFilter()
for _f in getattr(logger, "filters", []):
    for _h in getattr(logger, "handlers", []):
        _h.addFilter(_f)
for _h in getattr(logger, "handlers", []):
    _h.addFilter(_child_filter)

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
        client_ip = _get_client_ip(request)
        now_ts = time.time()
        # Prune stale/empty buckets when dictionary grows to prevent unbounded memory growth
        if len(_RATE_BUCKETS) > 1000:
            stale_keys = [k for k, dq in _RATE_BUCKETS.items() if not dq or (now_ts - dq[-1]) > 60.0]
            for sk in stale_keys:
                _RATE_BUCKETS.pop(sk, None)
            if len(_RATE_BUCKETS) > 2000:
                _RATE_BUCKETS.clear()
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
            samesite="none" if _is_prod else "lax",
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


_health_cache: dict[str, object] = {"ts": 0.0, "unreconciled": 0, "regime": None}


@app.get("/health")
@app.get("/api/v1/health")
async def health_check():
    """Instant, zero-I/O liveness probe (< 2ms) so Render Free 0.1 vCPU never times out."""
    now_ts = time.time()
    regime = _health_cache.get("regime") or {"nifty_ltp": None, "regime_status": "ONLINE"}
    unreconciled = _health_cache.get("unreconciled") or 0
    heartbeat_ages = {
        name: round(now_ts - ts, 1)
        for name, ts in _worker_heartbeats.items()
    }
    return {
        "status": "ONLINE",
        "service": "Pulse91 Core Engine",
        "market": "NSE / BSE Live Simulator",
        "nifty_50": regime.get("nifty_ltp"),
        "regime": regime.get("regime_status", "ONLINE"),
        "broker_mode": "SANDBOX",
        "db_ok": bool(supabase_service.is_active),
        "feed_circuit_open": bool(getattr(market_data_engine, "is_circuit_open", lambda: False)()),
        "rss_mb": _get_rss_mb(),
        "unreconciled_orders_count": unreconciled,
        "worker_heartbeat_ages": heartbeat_ages,
        "timestamp": datetime.datetime.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST"),
    }


@app.post("/api/v1/cron/tick")
async def cron_tick(x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret")):
    """External 5-minute watchdog endpoint: verifies worker heartbeats and triggers premarket/market tasks."""
    expected = os.getenv("CRON_SECRET", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="CRON_SECRET is not configured on server.")
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, expected):
        raise HTTPException(status_code=401, detail="Invalid X-Cron-Secret.")

    now_ts = time.time()
    restarted: list[str] = []
    factories = {
        "autotrader": (autotrader_background_worker, 90.0),
        "watchlist": (watchlist_alert_worker, 360.0),
        "broadcaster": (market_broadcaster_worker, 90.0),
    }
    for name, (coro_fn, max_age) in factories.items():
        task = _worker_tasks.get(name)
        last_hb = _worker_heartbeats.get(name, 0.0)
        if task is None or task.done() or (last_hb > 0 and (now_ts - last_hb) > max_age):
            if task and not task.done():
                task.cancel()
            _worker_tasks[name] = asyncio.create_task(coro_fn())
            restarted.append(name)

    premarket_synced = await _run_premarket_sync_if_needed()
    return {
        "ok": True,
        "restarted_workers": restarted,
        "premarket_synced": premarket_synced,
        "unreconciled_orders_count": broker_engine.count_unreconciled_orders(),
        "timestamp": datetime.datetime.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST"),
    }

# Active WebSocket Connections Pool
connected_clients = set()

async def autotrader_background_worker():
    """
    Runs in background, checking entry and exit conditions when autotrader is active.
    Safety guard: skips background live cycles outside production unless ENABLE_LOCAL_AUTOTRADER=true,
    preventing local dev machines sharing prod Supabase from firing broker orders from unregistered IPs.
    """
    enable_local = os.getenv("ENABLE_LOCAL_AUTOTRADER", "").lower() == "true"
    while True:
        _worker_heartbeats["autotrader"] = time.time()
        try:
            if (_is_prod or enable_local) and (autotrader_engine.is_active or autotrader_engine.has_managed_auto_exits):
                await autotrader_engine.run_cycle()
        except Exception as e:
            logger.error(f"AutoTrader background cycle error: {e}")
        await asyncio.sleep(4.0)

async def watchlist_alert_worker():
    """
    Independent 5-minute worker:
    1. Performs once-daily pre-market (08:15-09:10 IST) refresh of NSE index constituents & equity master.
    2. Checks starred watchlist triggers (Pivot Breakout & Confluence >= 80) during NSE market hours.
    """
    from .services.watchlist_service import watchlist_service

    while True:
        _worker_heartbeats["watchlist"] = time.time()
        try:
            await _run_premarket_sync_if_needed()
            await asyncio.to_thread(watchlist_service.evaluate_watchlist_alerts)
        except Exception as e:
            logger.warning(f"Watchlist alert worker note: {e}")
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
        _worker_heartbeats["broadcaster"] = time.time()
        sleep_secs = 60.0
        try:
            if connected_clients:
                regime = await asyncio.to_thread(market_data_engine.get_market_regime)
                _health_cache["regime"] = regime
                _health_cache["ts"] = time.time()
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
    origin = websocket.headers.get("origin")
    if _is_prod and origin and origin not in _allowed_origins:
        await websocket.close(code=1008)
        return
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
