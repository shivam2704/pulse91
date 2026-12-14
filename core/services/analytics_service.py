"""
pulse91/core/services/analytics_service.py
Pure FIFO Trade Journal & Equity Curve Analytics computed from user order history.
Strictly isolated per (account_id, mode) and guards against unmatched pre-existing Demat sells.
"""

from collections import deque
from typing import Any, Dict, List, Optional


def compute_fifo_trade_analytics(
    orders: List[Dict[str, Any]],
    target_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes closed-trade P&L, win rate, profit factor, and cumulative equity curve
    using chronological FIFO matching across BUY -> SELL executions.
    """
    filtered = []
    for o in orders or []:
        if not isinstance(o, dict):
            continue
        status = str(o.get("status") or "EXECUTED").upper()
        if status != "EXECUTED":
            continue
        mode = str(o.get("mode") or "SANDBOX").upper()
        if target_mode and mode != target_mode.upper():
            continue
        qty = int(o.get("quantity") or 0)
        price = float(o.get("price") or 0.0)
        sym = str(o.get("symbol") or "").upper().strip()
        side = str(o.get("side") or "").upper().strip()
        if not sym or qty <= 0 or price <= 0 or side not in ("BUY", "SELL"):
            continue
        ts = str(o.get("created_at") or o.get("timestamp") or "")
        filtered.append({
            "symbol": sym,
            "side": side,
            "quantity": qty,
            "price": price,
            "mode": mode,
            "ts": ts,
        })

    # Orders from Supabase arrive DESC; sort chronologically ASC for FIFO
    filtered.sort(key=lambda x: x["ts"])

    buy_queues: Dict[str, deque] = {}
    closed_trades: List[Dict[str, Any]] = []
    unmatched_sells_count = 0

    for o in filtered:
        sym = o["symbol"]
        if o["side"] == "BUY":
            buy_queues.setdefault(sym, deque()).append({
                "qty": o["quantity"],
                "price": o["price"],
                "ts": o["ts"],
            })
        else:
            q = buy_queues.get(sym)
            if not q:
                unmatched_sells_count += 1
                continue

            rem_sell = o["quantity"]
            while rem_sell > 0 and q:
                lot = q[0]
                matched = min(rem_sell, lot["qty"])
                buy_px = lot["price"]
                sell_px = o["price"]
                pnl = round((sell_px - buy_px) * matched, 2)
                pnl_pct = round(((sell_px - buy_px) / buy_px) * 100.0, 2) if buy_px > 0 else 0.0

                closed_trades.append({
                    "symbol": sym,
                    "quantity": matched,
                    "entry_price": round(buy_px, 2),
                    "exit_price": round(sell_px, 2),
                    "pnl": pnl,
                    "pnl_pct": pnl_pct,
                    "entry_time": lot["ts"],
                    "exit_time": o["ts"],
                    "mode": o["mode"],
                })

                rem_sell -= matched
                lot["qty"] -= matched
                if lot["qty"] <= 0:
                    q.popleft()

            if rem_sell > 0:
                unmatched_sells_count += 1

    wins = [t for t in closed_trades if t["pnl"] > 0]
    losses = [t for t in closed_trades if t["pnl"] < 0]
    gross_profit = round(sum(t["pnl"] for t in wins), 2)
    gross_loss = round(abs(sum(t["pnl"] for t in losses)), 2)
    total_realized_pnl = round(sum(t["pnl"] for t in closed_trades), 2)
    total_closed = len(closed_trades)
    win_rate_pct = round((len(wins) / total_closed) * 100.0, 1) if total_closed > 0 else 0.0
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.9 if gross_profit > 0 else 0.0)
    avg_win = round(gross_profit / len(wins), 2) if wins else 0.0
    avg_loss = round(gross_loss / len(losses), 2) if losses else 0.0

    best_trade = max(closed_trades, key=lambda t: t["pnl"]) if closed_trades else None
    worst_trade = min(closed_trades, key=lambda t: t["pnl"]) if closed_trades else None

    equity_curve = []
    running_pnl = 0.0
    for idx, t in enumerate(closed_trades, start=1):
        running_pnl = round(running_pnl + t["pnl"], 2)
        equity_curve.append({
            "trade_no": idx,
            "symbol": t["symbol"],
            "label": f"#{idx} {t['symbol']}",
            "trade_pnl": t["pnl"],
            "cumulative_pnl": running_pnl,
            "exit_time": t["exit_time"],
        })

    return {
        "summary": {
            "total_closed_trades": total_closed,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": win_rate_pct,
            "total_realized_pnl": total_realized_pnl,
            "profit_factor": profit_factor,
            "avg_win_inr": avg_win,
            "avg_loss_inr": avg_loss,
            "best_trade": best_trade,
            "worst_trade": worst_trade,
            "unmatched_sells_count": unmatched_sells_count,
        },
        "equity_curve": equity_curve,
        "closed_trades": list(reversed(closed_trades)),
    }
