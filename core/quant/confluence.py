"""
pulse91/core/quant/confluence.py
The 5-Pillar Confluence Scoring Engine v2 for Indian Equities.

Key v2 design principles:
1. Pre-scoring hard gates (data sufficiency, surveillance series, ADTV liquidity,
   minimum volatility/activity floor, institutional ownership, promoter pledge).
2. Zero flatline inflation (strict `>` MA comparisons, zero-change days excluded
   from up/down volume, no fake ma200=ma50 collapse for newly listed stocks).
3. Orthogonal 5-pillar weighting (15 + 15 + 25 + 25 + 20 = 100 pts) integrating
   REAL NSE Full Bhavcopy Delivery %, Shareholding (FII/DII/Promoter/QoQ Δ/Pledge),
   Sales Growth, Balance-Sheet D/E, Operating Cash Flow (CFO/PAT), and P/E guard.
"""

from typing import Dict, Any, List, Optional, Tuple
from ..services import market_data_engine
from .vcp import minervini_vcp_engine


# Normalized keyword -> sector beta mapping aligned with NSE official Industry names
_SECTOR_BETA_RULES: List[Tuple[Tuple[str, ...], float]] = [
    (("defence", "aerospace", "electronic", "ems"), 1.25),
    (("capital goods", "engineering", "industrial", "infrastructure", "construction"), 1.20),
    (("consumer internet", "new age", "internet", "media", "realty", "real estate"), 1.20),
    (("retail", "fashion", "consumer durables", "consumer services", "textile"), 1.15),
    (("automobile", "auto component", "auto "), 1.10),
    (("information technology", "software", "it "), 1.05),
    (("metal", "mining", "steel", "aluminium", "copper"), 1.10),
    (("financial", "bank", "nbfc", "insurance", "broking"), 1.00),
    (("oil", "gas", "energy", "chemical", "telecom"), 0.92),
    (("health", "pharma", "hospital", "biotech"), 0.80),
    (("power", "utilit"), 0.78),
    (("fmcg", "fast moving consumer", "food", "beverage"), 0.65),
]

_SURVEILLANCE_SERIES = {"BE", "BZ", "ST", "SM", "IT"}


def _resolve_sector_beta(sector: str) -> Tuple[float, bool]:
    """Maps NSE Industry or custom sector labels to beta; returns (beta, matched)."""
    s = (sector or "").strip().lower()
    if not s or s in ("diversified", "nse equity", "recent ipo", "equities"):
        return 1.00, False
    for keywords, beta in _SECTOR_BETA_RULES:
        if any(k in s for k in keywords):
            return beta, True
    return 1.00, False


class ConfluenceEngine:
    def __init__(self):
        self.market_data = market_data_engine

    def _extract_indicators(self, candles: List[Dict[str, Any]], ltp: float) -> Dict[str, Any]:
        """
        Derives authentic quant indicators directly from real exchange historical candlestick bars.
        Never fabricates fake long-term moving averages or neutral placeholders when history is missing.
        """
        if not candles or ltp <= 0:
            return {
                "ma20": None,
                "ma50": None,
                "ma150": None,
                "ma200": None,
                "ma200_prev20": None,
                "ma200_slope_pct": None,
                "rsi": None,
                "vol_surge": 0.0,
                "atr": 0.0,
                "atr_pct": 0.0,
                "high_52w": ltp,
                "low_52w": ltp,
                "pct_from_52w_high": 100.0,
                "pct_above_52w_low": 0.0,
                "up_down_vol_ratio": 0.0,
                "vwap_20": None,
                "adtv_20_cr": 0.0,
                "zero_vol_days_20": 20,
                "flat_days_ratio_20": 1.0,
                "ret_63d": 0.0,
                "ret_126d": 0.0,
                "ret_189d": None,
                "ret_252d": None,
                "ibd_rs_raw": None,
                "day_change_pct": 0.0,
                "bars_count": 0,
            }

        closes = [c["close"] for c in candles]
        highs = [c["high"] for c in candles]
        lows = [c["low"] for c in candles]
        vols = [c["volume"] for c in candles]
        bars_count = len(closes)

        # True Simple Moving Averages — None when history is insufficient (no fake fallbacks!)
        ma20 = round(sum(closes[-20:]) / 20.0, 2) if bars_count >= 20 else None
        ma50 = round(sum(closes[-50:]) / 50.0, 2) if bars_count >= 50 else None
        ma150 = round(sum(closes[-150:]) / 150.0, 2) if bars_count >= 150 else None
        ma200 = round(sum(closes[-200:]) / 200.0, 2) if bars_count >= 200 else None
        ma200_prev20 = round(sum(closes[-220:-20]) / 200.0, 2) if bars_count >= 220 else None
        ma200_slope_pct = (
            round(((ma200 - ma200_prev20) / ma200_prev20) * 100.0, 2)
            if (ma200 is not None and ma200_prev20 and ma200_prev20 > 0)
            else None
        )

        # Wilder-style 14-period RSI
        if bars_count >= 15:
            gains = []
            losses = []
            for i in range(bars_count - 14, bars_count):
                diff = closes[i] - closes[i - 1]
                gains.append(diff if diff > 0 else 0.0)
                losses.append(abs(diff) if diff < 0 else 0.0)
            avg_gain = sum(gains) / 14.0
            avg_loss = sum(losses) / 14.0
            if avg_gain == 0.0 and avg_loss == 0.0:
                rsi = 50.0
            elif avg_loss == 0.0:
                rsi = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi = round(100.0 - (100.0 / (1.0 + rs)), 1)
        else:
            rsi = None

        # Volume surge (latest volume vs prior 20-day average volume)
        if bars_count >= 21:
            avg_vol20 = sum(vols[-21:-1]) / 20.0
        else:
            avg_vol20 = sum(vols[:-1]) / max(1, len(vols) - 1) if bars_count >= 2 else 0.0
        vol_surge = round(vols[-1] / avg_vol20, 2) if avg_vol20 > 0 else 0.0

        # 14-period Average True Range (ATR) & ATR%
        if bars_count >= 15:
            trs = []
            for i in range(bars_count - 14, bars_count):
                h, l, prev_c = highs[i], lows[i], closes[i - 1]
                trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
            atr = round(sum(trs) / 14.0, 2)
        else:
            atr = 0.0
        atr_pct = round((atr / ltp) * 100.0, 2) if (ltp > 0 and atr > 0) else 0.0

        # 52-Week High / Low (strictly up to last 252 trading days)
        w_highs = highs[-252:]
        w_lows = lows[-252:]
        high_52w = max(w_highs)
        low_52w = min(w_lows)
        pct_from_high = round(((high_52w - ltp) / max(0.01, high_52w)) * 100.0, 1)
        pct_above_low = round(((ltp - low_52w) / max(0.01, low_52w)) * 100.0, 1)

        # Past 20 sessions: liquidity (ADTV in ₹ Cr), zero-vol count, flat-day ratio
        recent_20 = candles[-20:] if bars_count >= 20 else candles
        adtv_20_cr = round(
            (sum(c["close"] * max(0, c.get("volume", 0)) for c in recent_20) / max(1, len(recent_20))) / 1e7,
            2,
        )
        zero_vol_days_20 = sum(1 for c in recent_20 if (c.get("volume") or 0) <= 0)

        start_i = max(1, bars_count - 20)
        flat_days = 0
        up_vol = 0
        down_vol = 0
        move_days = 0
        for i in range(start_i, bars_count):
            prev_c = closes[i - 1]
            if prev_c <= 0:
                continue
            ret = (closes[i] - prev_c) / prev_c
            move_days += 1
            if abs(ret) < 0.001:
                flat_days += 1
                continue  # EXCLUDE flat days from up/down volume ratio!
            if ret > 0:
                up_vol += max(0, vols[i])
            else:
                down_vol += max(0, vols[i])
        flat_days_ratio_20 = round(flat_days / max(1, move_days), 2)
        if down_vol > 0:
            up_down_vol_ratio = round(up_vol / float(down_vol), 2)
        elif up_vol > 0:
            up_down_vol_ratio = 2.0  # Capped rather than infinity
        else:
            up_down_vol_ratio = 0.0  # Completely flat / zero directional volume

        # 20D VWAP
        total_pv = sum(
            ((c["high"] + c["low"] + c["close"]) / 3.0) * c["volume"]
            for c in recent_20
            if c.get("volume", 0) > 0
        )
        total_v = sum(c["volume"] for c in recent_20 if c.get("volume", 0) > 0)
        vwap_20 = round(total_pv / total_v, 2) if total_v > 0 else None

        # Multi-horizon returns for IBD-style Relative Strength
        day_change_pct = round(((ltp - closes[-2]) / closes[-2]) * 100.0, 2) if bars_count >= 2 and closes[-2] > 0 else 0.0

        def _ret(lookback: int) -> Optional[float]:
            if bars_count >= lookback and closes[-lookback] > 0:
                return round(((closes[-1] - closes[-lookback]) / closes[-lookback]) * 100.0, 2)
            return None

        r3 = _ret(63)
        if r3 is None and bars_count >= 2 and closes[0] > 0:
            r3 = round(((closes[-1] - closes[0]) / closes[0]) * 100.0, 2)
        r6 = _ret(126)
        r9 = _ret(189)
        r12 = _ret(252)

        # IBD weighted raw return (renormalized over available horizons)
        weighted_terms = [(0.40, r3), (0.20, r6), (0.20, r9), (0.20, r12)]
        avail = [(w, v) for w, v in weighted_terms if v is not None]
        if avail:
            w_sum = sum(w for w, _ in avail)
            ibd_rs_raw = round(sum(w * v for w, v in avail) / w_sum, 2)
        else:
            ibd_rs_raw = None

        return {
            "ma20": ma20,
            "ma50": ma50,
            "ma150": ma150,
            "ma200": ma200,
            "ma200_prev20": ma200_prev20,
            "ma200_slope_pct": ma200_slope_pct,
            "rsi": rsi,
            "vol_surge": vol_surge,
            "atr": atr,
            "atr_pct": atr_pct,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "pct_from_52w_high": pct_from_high,
            "pct_above_52w_low": pct_above_low,
            "up_down_vol_ratio": up_down_vol_ratio,
            "vwap_20": vwap_20,
            "adtv_20_cr": adtv_20_cr,
            "zero_vol_days_20": zero_vol_days_20,
            "flat_days_ratio_20": flat_days_ratio_20,
            "ret_63d": r3 if r3 is not None else 0.0,
            "ret_126d": r6 if r6 is not None else (r3 if r3 is not None else 0.0),
            "ret_189d": r9,
            "ret_252d": r12,
            "ibd_rs_raw": ibd_rs_raw,
            "day_change_pct": day_change_pct,
            "bars_count": bars_count,
        }

    def evaluate_stock(
        self,
        symbol: str,
        include_live_fundamentals: bool = True,
        rs_rank_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Runs the v2 5-Pillar Confluence Assessment with strict pre-scoring quality gates.
        """
        sym = symbol.upper()
        profile = self.market_data.get_stock_profile(sym, include_live_fundamentals=include_live_fundamentals)
        ltp = float(profile.get("ltp") or 0.0)
        regime = self.market_data.get_market_regime()

        # Shareholding requires per-stock Screener fetch (skipped on bulk pre-pass).
        # NSE Bhavcopy is a single daily cached CSV covering all stocks, so always include it!
        shareholding: Dict[str, Any] = {"available": False}
        bhavcopy: Optional[Dict[str, Any]] = None
        if include_live_fundamentals:
            try:
                shareholding = self.market_data.get_shareholding_pattern(sym) or {"available": False}
            except Exception:
                shareholding = {"available": False}
        try:
            bhavcopy = self.market_data.get_bhavcopy_entry(sym)
        except Exception:
            bhavcopy = None

        # Fetch authentic historical candles
        candles = self.market_data.generate_candles(sym, "D")
        indicators = self._extract_indicators(candles, ltp)

        # If no candles or invalid price, refuse to fabricate a mid-70s score!
        if indicators["bars_count"] == 0 or ltp <= 0:
            return self._build_unrated_response(sym, profile, ltp, indicators)

        # Compute all 5 orthogonal pillars (15 + 15 + 25 + 25 + 20 = 100 pts)
        p1_score, p1_details = self._calc_pillar_1_regime(regime, profile, indicators)
        p2_score, p2_details = self._calc_pillar_2_sector(profile.get("sector", "Diversified"), indicators, regime)
        p3_score, p3_details, tech_mode = self._calc_pillar_3_technical(sym, ltp, profile, indicators)
        p4_score, p4_details = self._calc_pillar_4_institutional(sym, ltp, shareholding, bhavcopy, indicators)
        p5_score, p5_details = self._calc_pillar_5_fundamental(profile)

        raw_score = round(p1_score + p2_score + p3_score + p4_score + p5_score, 1)

        # Trade Plan from real ATR
        atr = indicators["atr"] if indicators["atr"] > 0 else round(ltp * 0.02, 2)
        entry_low = round(ltp * 0.998, 2)
        entry_high = round(ltp * 1.004, 2)
        sl_distance = max(atr * 1.5, ltp * 0.02)
        sl_price = round(ltp - sl_distance, 2)
        sl_percent = round(((ltp - sl_price) / ltp) * 100.0, 2)
        target_1 = round(ltp + (sl_distance * 2.0), 2)
        target_1_pct = round(((target_1 - ltp) / ltp) * 100.0, 2)
        target_2 = round(ltp + (sl_distance * 3.2), 2)
        target_2_pct = round(((target_2 - ltp) / ltp) * 100.0, 2)

        # Hard & Soft Quality / Risk Gates (cap score explicitly with reasons!)
        score_cap = 100.0
        gate_flags: List[str] = []

        def _cap(limit: float, reason: str) -> None:
            nonlocal score_cap
            if limit < score_cap:
                score_cap = limit
            gate_flags.append(reason)

        bars_count = indicators["bars_count"]
        adtv_cr = indicators["adtv_20_cr"]
        atr_pct = indicators["atr_pct"]
        flat_ratio = indicators["flat_days_ratio_20"]
        zero_vol_days = indicators["zero_vol_days_20"]

        # 1. Limited history gate
        if bars_count < 30:
            _cap(49.9, f"Limited Listing History ({bars_count} sessions)")
        elif bars_count < 60:
            _cap(64.9, f"Short Trading History ({bars_count} sessions)")

        # 2. Surveillance / Non-EQ series gate (BE/BZ/SM/ST)
        if bhavcopy and bhavcopy.get("series") in _SURVEILLANCE_SERIES:
            _cap(54.9, f"Surveillance / Non-EQ Series ({bhavcopy['series']})")

        # 3. Liquidity gates (ADTV ₹ Cr + trade count + zero-volume sessions)
        if zero_vol_days >= 3:
            _cap(44.9, f"Stale Trading ({zero_vol_days}/20 zero-volume days)")
        if adtv_cr < 0.5:
            _cap(49.9, f"Illiquid Stock (ADTV ₹{adtv_cr:.2f} Cr/day)")
        elif adtv_cr < 2.0:
            _cap(64.9, f"Thin Liquidity (ADTV ₹{adtv_cr:.2f} Cr/day)")
        if bhavcopy and bhavcopy.get("no_of_trades", 0) < 500:
            _cap(54.9, f"Very Low Trade Count ({bhavcopy.get('no_of_trades', 0)} trades/day)")

        # 4. Volatility / Activity floor & blow-off ceiling
        if atr_pct < 0.75 or flat_ratio >= 0.45:
            _cap(54.9, f"Low Volatility / Flat Action (ATR {atr_pct:.2f}%, {int(flat_ratio * 100)}% flat days)")
        elif atr_pct > 8.0:
            _cap(64.9, f"Excessive Volatility (ATR {atr_pct:.2f}%)")

        # 5. Stop-loss risk ceiling (Minervini max 10% SL)
        wide_stop_loss = sl_percent > 10.0
        if wide_stop_loss:
            _cap(79.9, f"Wide Stop-Loss ({sl_percent:.1f}% > 10% cap)")

        # 6. Institutional Ownership & Promoter Pledge gates (fixes Promoter+Public-only inflation!)
        if shareholding.get("available"):
            inst_pct = float(shareholding.get("inst_pct") or 0.0)
            pledged_pct = shareholding.get("pledged_pct")
            if pledged_pct is not None and pledged_pct > 25.0:
                _cap(49.9, f"High Promoter Pledge ({pledged_pct:.1f}%)")
            elif pledged_pct is not None and pledged_pct > 10.0:
                _cap(69.9, f"Elevated Promoter Pledge ({pledged_pct:.1f}%)")
            if inst_pct < 1.0:
                _cap(64.9, f"No Institutional Backing (FII+DII {inst_pct:.1f}% — Promoter/Public only)")
            elif inst_pct < 5.0:
                _cap(74.9, f"Low Institutional Backing (FII+DII {inst_pct:.1f}%)")

        # 7. Fundamental availability & weakness gates
        fundamentals_unavailable = bool(p5_details.get("fundamentals_unavailable"))
        weak_fundamentals = (not fundamentals_unavailable) and (p5_score < 6.0)  # < 30% of 20 pts
        if fundamentals_unavailable:
            _cap(69.9, "Fundamentals Unavailable (Score Capped)")
        elif weak_fundamentals:
            _cap(64.9, f"Weak Fundamentals ({p5_score:.1f}/20)")

        if weak_fundamentals and wide_stop_loss:
            _cap(64.9, "Weak Fundamentals & Wide Stop-Loss")

        # 8. Bearish regime ceiling (never emit STRONG BUY when Nifty is in correction)
        if not regime.get("is_market_bullish", True) and score_cap > 79.9:
            _cap(79.9, "Bearish / Consolidating Nifty Regime")

        total_score = round(min(raw_score, score_cap), 1)
        gated = total_score < raw_score

        if total_score >= 80.0:
            verdict = "STRONG BUY"
            action_badge = "CONFLUENCE_HIGH"
            conviction_rate = "High-Confluence Setup"
        elif total_score >= 65.0:
            verdict = "MOMENTUM BUY"
            action_badge = "CONFLUENCE_MEDIUM"
            conviction_rate = "Momentum (Risk-Gated)" if gated else "Momentum Setup"
        elif total_score >= 45.0:
            verdict = "NEUTRAL / WATCHLIST"
            action_badge = "CONFLUENCE_NEUTRAL"
            conviction_rate = "Risk-Gated Watchlist" if gated else "Neutral / Watchlist"
        else:
            verdict = "AVOID / BEARISH"
            action_badge = "CONFLUENCE_LOW"
            conviction_rate = "Weak / High Risk"

        # Divergence Warning
        divergence_reasons = []
        if (p3_score >= 18.0 or p2_score >= 11.0) and weak_fundamentals:
            divergence_reasons.append("Weak Fundamentals")
        if (p3_score >= 18.0 or p2_score >= 11.0) and not regime.get("is_market_bullish", True):
            divergence_reasons.append("Bearish Nifty Regime")
        if (p3_score >= 18.0 or p2_score >= 11.0) and wide_stop_loss:
            divergence_reasons.append(f"Wide Stop-Loss ({sl_percent:.1f}%)")
        if shareholding.get("available") and float(shareholding.get("inst_pct") or 0.0) < 5.0:
            divergence_reasons.append(f"Low FII+DII ({float(shareholding.get('inst_pct') or 0.0):.1f}%)")
        if adtv_cr < 2.0:
            divergence_reasons.append(f"Low Liquidity (₹{adtv_cr:.1f} Cr/d)")
        pe_ratio = profile.get("pe_ratio")
        if pe_ratio is not None and pe_ratio > 150.0:
            divergence_reasons.append(f"Extreme Valuation (P/E {pe_ratio:.0f}x)")
        divergence_warning = f"Caution: {' & '.join(divergence_reasons)}" if divergence_reasons else None

        holding_duration, horizon_name = self._determine_holding_duration(total_score, p3_details, p5_details)

        # Minervini VCP & CANSLIM Strategy Analytics
        trend_template = minervini_vcp_engine.evaluate_trend_template(ltp, indicators, rs_rank_override=rs_rank_override)
        vcp_pattern = minervini_vcp_engine.detect_vcp_pattern(sym, ltp, candles, indicators)
        canslim_eval = minervini_vcp_engine.evaluate_canslim(
            profile, indicators, regime=regime, shareholding=shareholding, rs_rank=trend_template.get("rs_rank")
        )
        stockbee_eval = minervini_vcp_engine.detect_stockbee_episodic_pivot(sym, ltp, candles, indicators)

        # Deterministic, plain-English score justification ("Why this score?")
        score_explanation = self._build_score_explanation(
            total_score=total_score,
            raw_score=raw_score,
            verdict=verdict,
            p_scores=(p1_score, p2_score, p3_score, p4_score, p5_score),
            p_details=(p1_details, p2_details, p3_details, p4_details, p5_details),
            profile=profile,
            shareholding=shareholding,
            bhavcopy=bhavcopy,
            indicators=indicators,
            trend_template=trend_template,
            gate_flags=gate_flags,
        )

        strategy_tags = []
        if trend_template["is_stage_2_uptrend"]:
            strategy_tags.append("STAGE_2_UPTREND")
        if vcp_pattern["is_vcp"]:
            strategy_tags.append("MINERVINI_VCP")
        if canslim_eval["canslim_composite_score"] >= 70:
            strategy_tags.append("CANSLIM_GROWTH")
        if stockbee_eval["has_episodic_pivot"]:
            strategy_tags.append("STOCKBEE_EP")
        if gated:
            strategy_tags.append("RISK_GATED")

        return {
            "symbol": sym,
            "company_name": profile["name"],
            "sector": profile["sector"],
            "ltp": ltp,
            "day_change_pct": indicators.get("day_change_pct", 0.0),
            "scored": True,
            "scoring_version": "v2",
            "confluence_score": total_score,
            "raw_confluence_score": raw_score,
            "score_cap": score_cap if gated else None,
            "gate_flags": gate_flags,
            "score_explanation": score_explanation,
            "divergence_warning": divergence_warning,
            "verdict": verdict,
            "action_badge": action_badge,
            "conviction_rate": conviction_rate,
            "holding_duration": holding_duration,
            "horizon_name": horizon_name,
            "strategy_tags": strategy_tags,
            "minervini_vcp": vcp_pattern,
            "trend_template": trend_template,
            "canslim": canslim_eval,
            "stockbee": stockbee_eval,
            "quality_metrics": {
                "adtv_20_cr": adtv_cr,
                "atr_pct": atr_pct,
                "flat_days_pct_20": round(flat_ratio * 100.0, 1),
                "bars_count": bars_count,
                "series": bhavcopy.get("series") if bhavcopy else None,
                "no_of_trades": bhavcopy.get("no_of_trades") if bhavcopy else None,
                "delivery_pct": bhavcopy.get("deliv_pct") if bhavcopy else None,
                "fii_dii_pct": shareholding.get("inst_pct") if shareholding.get("available") else None,
                "pledged_pct": shareholding.get("pledged_pct") if shareholding.get("available") else None,
            },
            "trade_plan": {
                "entry_range": f"₹{entry_low} - ₹{entry_high}",
                "stop_loss_price": sl_price,
                "stop_loss_pct": sl_percent,
                "target_1_price": target_1,
                "target_1_pct": target_1_pct,
                "target_2_price": target_2,
                "target_2_pct": target_2_pct,
                "risk_reward_ratio": "1 : 2.0 / 3.2",
            },
            "pillars": {
                "pillar_1_market_regime": {
                    "name": "Market Regime & Macro Context",
                    "weight": 15,
                    "score": round(p1_score, 1),
                    "passed": p1_score >= 10.5,
                    "details": p1_details,
                },
                "pillar_2_sector_momentum": {
                    "name": "Relative Strength vs NIFTY 50",
                    "weight": 15,
                    "score": round(p2_score, 1),
                    "passed": p2_score >= 10.5,
                    "details": p2_details,
                },
                "pillar_3_technical_structure": {
                    "name": "Technical Structure & Trend Quality",
                    "weight": 25,
                    "score": round(p3_score, 1),
                    "passed": p3_score >= 17.5,
                    "details": p3_details,
                },
                "pillar_4_institutional_footprint": {
                    "name": "Delivery %, Shareholding & Smart Money",
                    "weight": 25,
                    "score": round(p4_score, 1),
                    "passed": p4_score >= 17.5,
                    "details": p4_details,
                },
                "pillar_5_fundamental_health": {
                    "name": "Fundamentals & Forensic Quality",
                    "weight": 20,
                    "score": round(p5_score, 1),
                    "passed": p5_score >= 13.0,
                    "details": p5_details,
                },
            },
        }

    def _build_unrated_response(
        self,
        sym: str,
        profile: Dict[str, Any],
        ltp: float,
        indicators: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "symbol": sym,
            "company_name": profile.get("name", f"{sym} Ltd"),
            "sector": profile.get("sector", "NSE Equity"),
            "ltp": ltp,
            "day_change_pct": 0.0,
            "scored": False,
            "scoring_version": "v2",
            "confluence_score": 0.0,
            "raw_confluence_score": 0.0,
            "score_cap": 0.0,
            "gate_flags": ["Insufficient Historical Candles (Unrated)"],
            "score_explanation": {
                "summary": f"{sym} is unrated because real historical candle data is missing.",
                "strengths": [],
                "drags": ["No valid OHLCV price history available from exchange feed."],
                "gated": True,
            },
            "divergence_warning": "Insufficient market history to score reliably.",
            "verdict": "INSUFFICIENT DATA",
            "action_badge": "UNRATED",
            "conviction_rate": "Unrated — Missing Candles",
            "holding_duration": "N/A",
            "horizon_name": "UNRATED",
            "strategy_tags": ["UNRATED"],
            "minervini_vcp": {"is_vcp": False, "execution_state": "INSUFFICIENT_DATA", "vcp_score": 0.0, "contractions": "N/A", "pivot_buy_point": 0.0},
            "trend_template": {"is_stage_2_uptrend": False, "passed_criteria_count": "0/8", "rs_rank": 0, "ibd_rs_raw": None},
            "canslim": {"canslim_composite_score": 0.0, "canslim_grade": "Unrated", "quarterly_eps_growth": "N/A"},
            "stockbee": {"has_episodic_pivot": False, "setup_type": "Unrated", "volume_multiple": "N/A"},
            "quality_metrics": {"adtv_20_cr": 0.0, "atr_pct": 0.0, "bars_count": 0},
            "trade_plan": {
                "entry_range": "N/A",
                "stop_loss_price": 0.0,
                "stop_loss_pct": 0.0,
                "target_1_price": 0.0,
                "target_1_pct": 0.0,
                "target_2_price": 0.0,
                "target_2_pct": 0.0,
                "risk_reward_ratio": "N/A",
            },
            "pillars": {
                "pillar_1_market_regime": {"name": "Market Regime & Macro Context", "weight": 15, "score": 0.0, "passed": False, "details": {}},
                "pillar_2_sector_momentum": {"name": "Relative Strength vs NIFTY 50", "weight": 15, "score": 0.0, "passed": False, "details": {}},
                "pillar_3_technical_structure": {"name": "Technical Structure & Trend Quality", "weight": 25, "score": 0.0, "passed": False, "details": {}},
                "pillar_4_institutional_footprint": {"name": "Delivery %, Shareholding & Smart Money", "weight": 25, "score": 0.0, "passed": False, "details": {}},
                "pillar_5_fundamental_health": {"name": "Fundamentals & Forensic Quality", "weight": 20, "score": 0.0, "passed": False, "details": {}},
            },
        }

    def _calc_pillar_1_regime(self, regime: Dict[str, Any], profile: Dict[str, Any], indicators: Dict[str, Any]):
        """Pillar 1: Market Regime & Macro Context (Max 15 pts)."""
        score = 0.0
        details: Dict[str, Any] = {}
        sector = profile.get("sector", "Diversified")

        # 1. Macro Nifty Trend (6 pts)
        is_bullish = bool(regime.get("is_market_bullish", False))
        if is_bullish:
            score += 6.0
            details["nifty_trend"] = "BULLISH (Nifty above 50-EMA & ADX > 18)"
        else:
            score += 1.5
            details["nifty_trend"] = "CORRECTION / CONSOLIDATING (Below 50-EMA)"

        # 2. Normalized NSE Industry Beta vs Current Regime (4 pts)
        beta, matched = _resolve_sector_beta(sector)
        if not matched:
            score += 2.0
            details["regime_alignment"] = f"NEUTRAL BETA ({sector} unmapped)"
        elif is_bullish:
            if beta >= 1.10:
                score += 4.0
                details["regime_alignment"] = f"HIGH BETA EXPANSION ({sector}, β≈{beta:.2f})"
            elif beta >= 0.90:
                score += 3.0
                details["regime_alignment"] = f"INLINE WITH BENCHMARK ({sector}, β≈{beta:.2f})"
            else:
                score += 1.0
                details["regime_alignment"] = f"DEFENSIVE / LAGGING ({sector}, β≈{beta:.2f})"
        else:
            if beta < 0.90:
                score += 3.5
                details["regime_alignment"] = f"DEFENSIVE SHIELD ({sector}, β≈{beta:.2f})"
            elif beta < 1.10:
                score += 2.0
                details["regime_alignment"] = f"INLINE IN CORRECTION ({sector}, β≈{beta:.2f})"
            else:
                score += 0.5
                details["regime_alignment"] = f"HIGH BETA DRAWDOWN RISK ({sector}, β≈{beta:.2f})"

        # 3. Official FII/DII Net Cash Flow + Real ADX (5 pts)
        adx = regime.get("adx_14")
        net_flow = regime.get("fii_dii_net_flow_cr")
        flow_pt = 2.5 if (net_flow is not None and net_flow > 0) else (1.0 if net_flow is None else 0.5)
        adx_pt = 2.5 if (adx is not None and adx >= 20.0) else (1.0 if adx is None else 1.2)
        score += flow_pt + adx_pt

        flow_str = f"{net_flow:+.0f} Cr" if net_flow is not None else "N/A"
        adx_str = f"{adx:.1f}" if adx is not None else "N/A"
        adx_label = (
            "Unavailable"
            if adx is None
            else ("Strong Trend" if adx >= 25.0 else "Moderate Trend" if adx >= 18.0 else "Range-Bound")
        )
        details["macro_liquidity"] = f"FII/DII Net: ₹{flow_str} | ADX: {adx_str}"
        details["trend_strength"] = f"ADX {adx_str} ({adx_label})"

        return round(min(15.0, score), 1), details

    def _calc_pillar_2_sector(self, sector: str, indicators: Dict[str, Any], regime: Optional[Dict[str, Any]] = None):
        """Pillar 2: IBD-Weighted Relative Strength vs NIFTY 50 (Max 15 pts)."""
        regime = regime or {}
        bars_count = int(indicators.get("bars_count") or 0)
        stock_ret_63d = float(indicators.get("ret_63d") or 0.0)
        stock_ret_126d = float(indicators.get("ret_126d") or stock_ret_63d)
        stock_ret_189d = indicators.get("ret_189d")
        stock_ret_252d = indicators.get("ret_252d")

        raw_n63 = float(regime.get("nifty_ret_63d") or 0.0)
        n63 = round(raw_n63 * min(1.0, max(1, bars_count) / 63.0), 2) if bars_count < 63 else raw_n63
        n126 = float(regime.get("nifty_ret_126d") or n63)
        n189 = float(regime.get("nifty_ret_189d") or n126)
        n252 = float(regime.get("nifty_ret_252d") or n189)

        terms = [(0.40, stock_ret_63d - n63)]
        if bars_count >= 126:
            terms.append((0.20, stock_ret_126d - n126))
        if stock_ret_189d is not None:
            terms.append((0.20, stock_ret_189d - n189))
        if stock_ret_252d is not None:
            terms.append((0.20, stock_ret_252d - n252))
        w_sum = sum(w for w, _ in terms)
        weighted_alpha = sum(w * a for w, a in terms) / w_sum

        rs_ratio = round((1.0 + stock_ret_63d / 100.0) / max(0.5, 1.0 + n63 / 100.0), 2)

        # Alpha score (max 12 pts); neutral 0 alpha = 6 pts
        base_rs_score = max(0.0, min(12.0, 6.0 + (weighted_alpha * 0.30)))

        # Proximity to 52W High bonus (max 3 pts) — ONLY for active stocks with >= 60 bars!
        pct_from_high = float(indicators.get("pct_from_52w_high") or 100.0)
        atr_pct = float(indicators.get("atr_pct") or 0.0)
        if bars_count >= 60 and atr_pct >= 0.75:
            high_bonus = 3.0 if pct_from_high <= 12.0 else (1.5 if pct_from_high <= 22.0 else 0.0)
        else:
            high_bonus = 0.0

        final_score = round(min(15.0, base_rs_score + high_bonus), 1)
        if weighted_alpha >= 10.0:
            quadrant = "LEADING_OUTPERFORMER"
        elif weighted_alpha >= 1.5:
            quadrant = "BENCHMARK_OUTPERFORMING"
        elif weighted_alpha >= -6.0:
            quadrant = "INLINE_CONSOLIDATION"
        else:
            quadrant = "LAGGING_UNDERPERFORMER"

        details = {
            "sector_name": sector,
            "relative_strength_vs_nifty": rs_ratio,
            "relative_strength_ratio": rs_ratio,
            "stock_return_3m": stock_ret_63d,
            "nifty_return_3m": n63,
            "weighted_alpha": round(weighted_alpha, 2),
            "quadrant": quadrant,
            "summary": f"{sector} RS: {rs_ratio}x vs Nifty (3M {stock_ret_63d:+.1f}% vs {n63:+.1f}%, α={weighted_alpha:+.1f}%)",
        }
        return final_score, details

    def _calc_pillar_3_technical(
        self,
        symbol: str,
        ltp: float,
        profile: Dict[str, Any],
        indicators: Dict[str, Any],
    ):
        """
        Pillar 3: Technical Structure & Trend Quality (Max 25 pts).
        Uses strict `>` comparisons and real ma20/ma50/ma150/ma200 + ATR% activity quality.
        """
        score = 0.0
        details: Dict[str, Any] = {}

        ma20 = indicators.get("ma20")
        ma50 = indicators.get("ma50")
        ma150 = indicators.get("ma150")
        ma200 = indicators.get("ma200")
        ma200_slope = indicators.get("ma200_slope_pct")
        rsi = indicators.get("rsi")
        vol_surge = float(indicators.get("vol_surge") or 0.0)
        atr = float(indicators.get("atr") or 0.0)
        atr_pct = float(indicators.get("atr_pct") or 0.0)
        day_chg = float(indicators.get("day_change_pct") or 0.0)
        adtv_cr = float(indicators.get("adtv_20_cr") or 0.0)

        # 1. Strict Moving Average Stack (10 pts) — no fake ma200 credit on short history!
        if ma20 and ma50 and ma150 and ma200 and ltp > ma20 > ma50 > ma150 > ma200:
            tech_mode = "STAGE_2_LEADER"
            slope_bonus = 1.0 if (ma200_slope is not None and ma200_slope > 0) else 0.0
            score += 9.0 + slope_bonus
            details["moving_averages"] = f"STRICT STAGE 2 (LTP > 20 > 50 > 150 > 200-DMA ₹{ma200})"
        elif ma50 and ma200 and ltp > ma50 > ma200:
            tech_mode = "STAGE_2_LEADER"
            score += 7.5
            details["moving_averages"] = f"ABOVE 50 & 200-DMA (LTP > ₹{ma50} > ₹{ma200})"
        elif ma20 and ma50 and ltp > ma20 > ma50:
            tech_mode = "STAGE_1_CONSOLIDATION"
            score += 5.5 if ma200 is None else 6.0
            details["moving_averages"] = f"SHORT-TERM UPTREND (LTP > 20-DMA ₹{ma20} > 50-DMA ₹{ma50})"
        elif ma200 and ltp > ma200:
            tech_mode = "STAGE_1_CONSOLIDATION"
            score += 3.5
            details["moving_averages"] = f"CONSOLIDATING ABOVE 200-DMA (₹{ma200})"
        elif ma20 and ltp > ma20:
            tech_mode = "STAGE_1_CONSOLIDATION"
            score += 2.5
            details["moving_averages"] = f"EARLY BASE (LTP > 20-DMA ₹{ma20})"
        else:
            tech_mode = "STAGE_4_LAGGARD"
            score += 0.5
            ref = f"200-DMA ₹{ma200}" if ma200 else (f"50-DMA ₹{ma50}" if ma50 else "key MAs")
            details["moving_averages"] = f"BEARISH / BELOW {ref}"

        # 2. Volatility & Activity Quality (5 pts) — rewards tradable swings, penalizes flatlines & blow-offs
        if 1.5 <= atr_pct <= 5.5:
            score += 5.0
            details["supertrend"] = f"HEALTHY SWING VOLATILITY (ATR {atr_pct:.2f}% | Floor ₹{round(ltp - atr * 2.0, 2)})"
        elif 1.0 <= atr_pct < 1.5 or 5.5 < atr_pct <= 7.0:
            score += 3.0
            details["supertrend"] = f"MODERATE VOLATILITY (ATR {atr_pct:.2f}%)"
        elif atr_pct < 0.75:
            score += 0.0
            details["supertrend"] = f"DEAD / FLAT PRICE ACTION (ATR {atr_pct:.2f}%)"
        else:
            score += 1.0
            details["supertrend"] = f"LOW / EXTREME VOLATILITY (ATR {atr_pct:.2f}%)"

        # 3. 14-period RSI Momentum (5 pts) — dead neutral 47–53 no longer gets high momentum credit!
        if rsi is None:
            details["rsi_14"] = "N/A (Insufficient bars)"
        elif 55.0 <= rsi <= 70.0:
            score += 5.0
            details["rsi_14"] = f"{rsi:.1f} (OPTIMAL MOMENTUM ZONE)"
        elif 70.0 < rsi <= 78.0:
            score += 3.0
            details["rsi_14"] = f"{rsi:.1f} (Strong / Slightly Extended)"
        elif 53.0 < rsi < 55.0 or rsi > 78.0:
            score += 2.0
            details["rsi_14"] = f"{rsi:.1f} (Transitional / Overbought)"
        elif 45.0 <= rsi <= 53.0:
            score += 1.5
            details["rsi_14"] = f"{rsi:.1f} (Flat / Neutral Base)"
        else:
            score += 0.5
            details["rsi_14"] = f"{rsi:.1f} (Weak Momentum < 45)"

        # 4. Breakout Volume Surge (5 pts) — ONLY rewards liquid, upward-price volume!
        if adtv_cr >= 2.0 and vol_surge >= 1.5 and day_chg > 0:
            score += 5.0
            details["volume_surge"] = f"{vol_surge:.2f}x on +{day_chg:.1f}% (ADTV ₹{adtv_cr:.1f} Cr)"
        elif adtv_cr >= 2.0 and vol_surge >= 1.1 and day_chg >= 0:
            score += 3.0
            details["volume_surge"] = f"{vol_surge:.2f}x (Healthy Liquid Activity)"
        elif adtv_cr >= 2.0 and vol_surge < 1.0:
            score += 1.0 if day_chg >= -1.5 else 0.0
            details["volume_surge"] = f"{vol_surge:.2f}x (Low Rel. Vol / Dry-Up, ADTV ₹{adtv_cr:.1f} Cr/d)"
        elif adtv_cr >= 2.0:
            score += 0.5
            details["volume_surge"] = f"{vol_surge:.2f}x (Down-Day Selling, ADTV ₹{adtv_cr:.1f} Cr/d)"
        elif adtv_cr >= 0.5 and vol_surge >= 1.0:
            score += 1.5
            details["volume_surge"] = f"{vol_surge:.2f}x (Thin Liquidity ₹{adtv_cr:.1f} Cr/d)"
        else:
            score += 0.0
            details["volume_surge"] = f"{vol_surge:.2f}x (Weak / Illiquid ₹{adtv_cr:.1f} Cr/d)"

        details["atr"] = atr
        details["atr_pct"] = atr_pct
        return round(min(25.0, score), 1), details, tech_mode

    def _calc_pillar_4_institutional(
        self,
        symbol: str,
        ltp: float,
        shareholding: Dict[str, Any],
        bhavcopy: Optional[Dict[str, Any]],
        indicators: Dict[str, Any],
    ):
        """
        Pillar 4: REAL Institutional Footprint — NSE Delivery %, Shareholding (FII+DII) & QoQ Δ (Max 25 pts).
        Zero double-counting of vol_surge!
        """
        score = 0.0
        details: Dict[str, Any] = {}
        day_chg = float(indicators.get("day_change_pct") or 0.0)
        up_down_ratio = float(indicators.get("up_down_vol_ratio") or 0.0)
        vwap_20 = indicators.get("vwap_20")

        # 1. Real NSE Bhavcopy Delivery % Conviction (10 pts)
        # Note: illiquid microcaps naturally print 70-95% delivery due to zero intraday interest,
        # so high delivery % only earns full conviction when trade count & ADTV are institutional.
        deliv_pct = bhavcopy.get("deliv_pct") if bhavcopy else None
        adtv_cr = float(indicators.get("adtv_20_cr") or 0.0)
        trades = int(bhavcopy.get("no_of_trades") or 0) if bhavcopy else 0
        if deliv_pct is not None:
            is_liquid_delivery = adtv_cr >= 2.0 and trades >= 500
            if not is_liquid_delivery:
                d_pts = 2.0 if deliv_pct >= 45.0 else 1.0
                d_label = f"Illiquid / Low-Trade Delivery ({trades} trades)"
            elif deliv_pct >= 55.0 and day_chg >= 0:
                d_pts = 10.0
                d_label = "HIGH DELIVERY ACCUMULATION"
            elif deliv_pct >= 45.0:
                d_pts = 7.5
                d_label = "Healthy Delivery Interest"
            elif deliv_pct >= 30.0:
                d_pts = 4.5
                d_label = "Moderate Delivery"
            else:
                d_pts = 1.5
                d_label = "Low Delivery (Intraday Churn)"
            score += d_pts
            details["delivery_percentage"] = f"{deliv_pct:.1f}% NSE Delivery ({d_label})"
            details["delivery_source"] = "NSE_BHAVCOPY"
        else:
            # Conservative fallback using STRICT up/down volume (flat days excluded), max 5/10!
            if up_down_ratio >= 1.4 and vwap_20 and ltp > vwap_20:
                d_pts = 5.0
            elif up_down_ratio >= 1.1:
                d_pts = 3.5
            elif up_down_ratio >= 0.8:
                d_pts = 2.0
            else:
                d_pts = 0.5
            score += d_pts
            details["delivery_percentage"] = f"{up_down_ratio:.2f}x Up/Down Vol (NSE Bhavcopy N/A)"
            details["delivery_source"] = "OHLCV_PROXY"

        # 2. Institutional Ownership Level: FII + DII % (8 pts)
        # Directly stops pure Promoter + Public stocks from scoring like institutional leaders!
        if shareholding and shareholding.get("available"):
            inst_pct = float(shareholding.get("inst_pct") or 0.0)
            fii_pct = float(shareholding.get("fii_pct") or 0.0)
            dii_pct = float(shareholding.get("dii_pct") or 0.0)
            prom_pct = shareholding.get("promoter_pct")
            pledged_pct = shareholding.get("pledged_pct")

            if inst_pct >= 25.0:
                score += 8.0
                inst_label = "Strong Institutional Base"
            elif inst_pct >= 15.0:
                score += 6.0
                inst_label = "Solid Institutional Backing"
            elif inst_pct >= 5.0:
                score += 4.0
                inst_label = "Moderate Institutional Presence"
            elif inst_pct >= 1.0:
                score += 1.5
                inst_label = "Minimal Institutional Presence"
            else:
                score += 0.0
                inst_label = "Promoter + Public Only (No Institutional Backing)"

            # 3. QoQ Smart Money Delta + Promoter Stability & Pledge (7 pts)
            fii_d = shareholding.get("fii_delta_qoq")
            dii_d = shareholding.get("dii_delta_qoq")
            inst_d = shareholding.get("inst_delta_qoq")
            prom_d = shareholding.get("promoter_delta_qoq")

            if fii_d is not None and dii_d is not None and fii_d > 0 and dii_d > 0:
                trend_pts = 7.0
                trend_lbl = f"Conjoint FII+DII Accumulation ({inst_d:+.2f}% QoQ)"
            elif inst_d is not None and inst_d >= 0.5:
                trend_pts = 5.5
                trend_lbl = f"Net Institutional Buying ({inst_d:+.2f}% QoQ)"
            elif inst_d is not None and inst_d >= -0.25:
                trend_pts = 3.5
                trend_lbl = f"Stable Institutional Holding ({inst_d:+.2f}% QoQ)"
            elif inst_d is not None:
                trend_pts = 1.0
                trend_lbl = f"Institutional Distribution ({inst_d:+.2f}% QoQ)"
            else:
                trend_pts = 2.0
                trend_lbl = "QoQ Delta Unavailable"

            if prom_d is not None and prom_d < -1.5:
                trend_pts = max(0.0, trend_pts - 2.0)
                trend_lbl += f" | Promoter Exit ({prom_d:+.2f}%)"
            if pledged_pct is not None and pledged_pct > 25.0:
                trend_pts = 0.0
                trend_lbl += f" | HIGH PLEDGE {pledged_pct:.1f}%"
            elif pledged_pct is not None and pledged_pct > 10.0:
                trend_pts = max(0.0, trend_pts - 2.0)
                trend_lbl += f" | Pledge {pledged_pct:.1f}%"

            score += trend_pts
            p_txt = f" | Prom {prom_pct:.1f}%" if prom_pct is not None else ""
            details["vwap_flow"] = f"FII {fii_pct:.1f}% + DII {dii_pct:.1f}% = {inst_pct:.1f}%{p_txt} ({inst_label}) | {trend_lbl}"
        else:
            # Conservative fallback when shareholding wasn't fetched/available
            score += 3.0
            vwap_txt = f"20D VWAP ₹{vwap_20}" if vwap_20 else "VWAP N/A"
            details["vwap_flow"] = f"Shareholding N/A ({vwap_txt} | Up/Down Vol {up_down_ratio:.2f}x)"

        return round(min(25.0, max(0.0, score)), 1), details

    def _calc_pillar_5_fundamental(self, profile: Dict[str, Any]):
        """
        Pillar 5: Fundamental & Forensic Quality (Max 20 pts).
        Combines PAT growth, Sales growth, ROCE + Balance-Sheet D/E, CFO/PAT cash conversion, and P/E guard.
        """
        score = 0.0
        details: Dict[str, Any] = {}

        pat = profile.get("pat_growth_yoy")
        sales = profile.get("sales_growth_yoy")
        roce = profile.get("roce_pct")
        debt_eq = profile.get("debt_to_equity")
        cfo_to_pat = profile.get("cfo_to_pat")
        pe = profile.get("pe_ratio")

        # Conservative penalty (4.5/20) when ALL live fundamentals are missing (NO free neutral bypass!)
        if pat is None and roce is None and sales is None and pe is None:
            details["pat_growth_yoy"] = "N/A (Live fundamentals unavailable)"
            details["roce_buffer"] = "N/A"
            details["earnings_cushion"] = "UNVERIFIED (Score Capped)"
            details["earnings_calendar"] = "Verify filings before trading"
            details["fundamentals_unavailable"] = True
            return 4.5, details

        # 1. Profit After Tax Growth (6 pts)
        if pat is None:
            score += 1.5
            details["pat_growth_yoy"] = "N/A"
        elif pat >= 20.0:
            score += 6.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (Strong Profit Expansion)"
        elif pat >= 10.0:
            score += 4.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (Steady Growth)"
        elif pat >= 0.0:
            score += 2.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (Modest Growth)"
        else:
            score += 0.0
            details["pat_growth_yoy"] = f"{pat:.1f}% (Contracting PAT)"

        # 2. Revenue / Sales Growth (4 pts)
        if sales is None:
            score += 1.0
            sales_txt = "Sales N/A"
        elif sales >= 15.0:
            score += 4.0
            sales_txt = f"Sales +{sales:.1f}%"
        elif sales >= 8.0:
            score += 2.5
            sales_txt = f"Sales +{sales:.1f}%"
        elif sales >= 0.0:
            score += 1.0
            sales_txt = f"Sales +{sales:.1f}%"
        else:
            score += 0.0
            sales_txt = f"Sales {sales:.1f}%"

        # 3. ROCE & Balance-Sheet Debt/Equity (5 pts)
        d_txt = f"{debt_eq:.2f}" if debt_eq is not None else "N/A"
        if roce is None:
            score += 1.0
            details["roce_buffer"] = f"ROCE N/A | D/E {d_txt}"
        elif roce >= 20.0 and (debt_eq is None or debt_eq < 0.6):
            score += 5.0
            details["roce_buffer"] = f"ROCE {roce:.1f}% | D/E {d_txt} (Pristine)"
        elif roce >= 15.0 and (debt_eq is None or debt_eq < 1.2):
            score += 3.5
            details["roce_buffer"] = f"ROCE {roce:.1f}% | D/E {d_txt} (Sound)"
        elif roce >= 10.0 and (debt_eq is None or debt_eq < 1.5):
            score += 2.0
            details["roce_buffer"] = f"ROCE {roce:.1f}% | D/E {d_txt} (Average)"
        else:
            score += 0.5
            if debt_eq is not None and debt_eq >= 1.2:
                roce_lbl = "High Debt / Weak Return"
            elif roce < 10.0 and (debt_eq is None or debt_eq < 0.6):
                roce_lbl = "Low Return / Low Debt"
            else:
                roce_lbl = "Weak Return / Elevated Debt"
            details["roce_buffer"] = f"ROCE {roce:.1f}% | D/E {d_txt} ({roce_lbl})"

        # 4. Forensic Cash Conversion CFO/PAT (3 pts) + Valuation P/E Sanity (2 pts)
        if cfo_to_pat is None:
            cfo_pts = 1.0
            cfo_txt = "CFO/PAT N/A"
        elif cfo_to_pat >= 0.8:
            cfo_pts = 3.0
            cfo_txt = f"CFO/PAT {cfo_to_pat:.2f}x (Cash-Backed)"
        elif cfo_to_pat >= 0.5:
            cfo_pts = 1.5
            cfo_txt = f"CFO/PAT {cfo_to_pat:.2f}x (Moderate)"
        else:
            cfo_pts = 0.0
            cfo_txt = f"CFO/PAT {cfo_to_pat:.2f}x (RED FLAG: Weak Cashflow)"

        if pe is None:
            pe_pts = 0.5
            pe_txt = "P/E N/A"
        elif 0 < pe <= 40:
            pe_pts = 2.0
            pe_txt = f"P/E {pe:.1f}x"
        elif 40 < pe <= 75:
            pe_pts = 1.0
            pe_txt = f"P/E {pe:.1f}x (Rich)"
        else:
            pe_pts = 0.0
            pe_txt = f"P/E {pe:.1f}x (Extreme / Loss)"

        score += cfo_pts + pe_pts
        details["earnings_cushion"] = f"{sales_txt} | {cfo_txt} | {pe_txt}"
        details["earnings_calendar"] = f"{sales_txt} • {cfo_txt} • {pe_txt}"
        return round(min(20.0, score), 1), details

    def _build_score_explanation(
        self,
        total_score: float,
        raw_score: float,
        verdict: str,
        p_scores: Tuple[float, float, float, float, float],
        p_details: Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]],
        profile: Dict[str, Any],
        shareholding: Dict[str, Any],
        bhavcopy: Optional[Dict[str, Any]],
        indicators: Dict[str, Any],
        trend_template: Dict[str, Any],
        gate_flags: List[str],
    ) -> Dict[str, Any]:
        """Builds a transparent, deterministic audit trail explaining every score."""
        p1, p2, p3, p4, p5 = p_scores
        p1_d, p2_d, p3_d, p4_d, p5_d = p_details
        strengths: List[str] = []
        drags: List[str] = []

        # P2: Relative Strength vs Nifty
        alpha = p2_d.get("weighted_alpha")
        if p2 >= 10.5 and alpha is not None:
            strengths.append(
                f"Outperforming Nifty: 3M {p2_d.get('stock_return_3m', 0):+.1f}% vs {p2_d.get('nifty_return_3m', 0):+.1f}% (α {alpha:+.1f}%)"
            )
        elif p2 < 7.0 and alpha is not None:
            drags.append(
                f"Lagging Nifty: 3M {p2_d.get('stock_return_3m', 0):+.1f}% vs {p2_d.get('nifty_return_3m', 0):+.1f}% (α {alpha:+.1f}%)"
            )

        # P3: Technical Structure & Activity
        ma200 = indicators.get("ma200")
        rsi = indicators.get("rsi")
        ltp = float(profile.get("ltp") or 0.0)
        if p3 >= 17.5:
            ma_note = f"Stage 2 above 20/50/150/200-DMA" if (trend_template.get("has_full_history") and p3 >= 18.0) else "Bullish MA structure"
            rsi_note = f", RSI {rsi:.1f}" if rsi is not None else ""
            strengths.append(f"{ma_note}{rsi_note} (ATR {indicators.get('atr_pct', 0):.2f}%)")
        elif p3 < 12.5:
            below_txt = f"Below 200-DMA ₹{ma200}" if (ma200 and ltp < ma200) else "Weak MA structure"
            rsi_note = f", RSI {rsi:.1f}" if rsi is not None else ""
            drags.append(f"{below_txt}{rsi_note}")

        if rsi is not None and rsi > 72.0:
            drags.append(f"Short-term extended (RSI {rsi:.1f})")

        adtv_cr = float(indicators.get("adtv_20_cr") or 0.0)
        if adtv_cr < 2.0:
            drags.append(f"Low liquidity (ADTV ₹{adtv_cr:.2f} Cr/day)")

        # P4: Delivery & Institutional Ownership
        deliv_pct = bhavcopy.get("deliv_pct") if bhavcopy else None
        trades = int(bhavcopy.get("no_of_trades") or 0) if bhavcopy else 0
        if shareholding and shareholding.get("available"):
            inst_pct = float(shareholding.get("inst_pct") or 0.0)
            fii_pct = float(shareholding.get("fii_pct") or 0.0)
            dii_pct = float(shareholding.get("dii_pct") or 0.0)
            inst_d = shareholding.get("inst_delta_qoq")
            d_str = f", {inst_d:+.2f}% QoQ" if inst_d is not None else ""
            if inst_pct >= 15.0:
                deliv_txt = f" • {deliv_pct:.1f}% NSE delivery" if (deliv_pct is not None and trades >= 500) else ""
                strengths.append(f"Institutional backing: FII {fii_pct:.1f}% + DII {dii_pct:.1f}% ({inst_pct:.1f}%{d_str}){deliv_txt}")
            elif inst_pct < 5.0:
                drags.append(f"Weak institutional backing: FII+DII {inst_pct:.1f}% (mostly Promoter/Public)")
            if inst_d is not None and inst_d < -0.5:
                drags.append(f"Institutional trimming ({inst_d:+.2f}% QoQ)")
            pledged = shareholding.get("pledged_pct")
            if pledged is not None and pledged > 10.0:
                drags.append(f"Promoter pledge {pledged:.1f}%")
        else:
            drags.append("Shareholding pattern unavailable")

        if deliv_pct is not None and deliv_pct < 35.0 and trades >= 500:
            drags.append(f"Low NSE delivery ({deliv_pct:.1f}% — mostly intraday)")

        # P5: Fundamentals, Cash Conversion & Valuation
        pat = profile.get("pat_growth_yoy")
        sales = profile.get("sales_growth_yoy")
        roce = profile.get("roce_pct")
        debt_eq = profile.get("debt_to_equity")
        cfo_to_pat = profile.get("cfo_to_pat")
        pe = profile.get("pe_ratio")

        if p5_d.get("fundamentals_unavailable"):
            drags.append("Live fundamentals unavailable (conservative 4.5/20)")
        else:
            growth_bits = []
            if pat is not None and pat >= 12.0:
                growth_bits.append(f"PAT +{pat:.1f}%")
            if sales is not None and sales >= 10.0:
                growth_bits.append(f"Sales +{sales:.1f}%")
            if cfo_to_pat is not None and cfo_to_pat >= 0.8:
                growth_bits.append(f"CFO/PAT {cfo_to_pat:.2f}x")
            if growth_bits:
                strengths.append("Fundamentals: " + ", ".join(growth_bits))
            if pat is not None and pat < 0:
                drags.append(f"Contracting profit (PAT {pat:.1f}%)")
            if cfo_to_pat is not None and cfo_to_pat < 0.5:
                drags.append(f"Weak cash conversion (CFO/PAT {cfo_to_pat:.2f}x)")
            if roce is not None and roce < 10.0:
                sec_l = str(profile.get("sector") or "").lower()
                ctx = " (normal capital intensity for sector)" if any(k in sec_l for k in ("power", "utilit", "bank", "financ")) else ""
                drags.append(f"Low ROCE {roce:.1f}%{ctx}")
            if pe is not None and pe > 150.0:
                drags.append(f"Extreme valuation (P/E {pe:.0f}x — priced for perfection)")
            elif pe is not None and pe > 75.0:
                drags.append(f"Rich valuation (P/E {pe:.1f}x)")
            if debt_eq is not None and debt_eq >= 1.2:
                sec_l = str(profile.get("sector") or "").lower()
                if any(k in sec_l for k in ("power", "utilit", "bank", "financ")):
                    drags.append(f"Leverage D/E {debt_eq:.2f} (sector-typical)")
                else:
                    drags.append(f"Elevated debt (D/E {debt_eq:.2f})")

        # P1: Regime drag
        if p1 < 9.0:
            drags.append("Headwind from Nifty regime / sector beta")

        gated = total_score < raw_score
        if gated:
            summary = f"Raw score {raw_score}/100 was capped at {total_score}/100 ({verdict}) due to {len(gate_flags)} risk/quality gate(s)."
        elif total_score >= 80.0:
            summary = f"Strong alignment across trend, institutional backing, and momentum ({total_score}/100)."
        elif total_score >= 65.0:
            summary = f"Constructive momentum setup ({total_score}/100), with a few factors still below Strong Buy level."
        elif total_score >= 45.0:
            summary = f"Mixed signals ({total_score}/100) — check the drags below before entering."
        else:
            summary = f"Weak technical/fundamental alignment ({total_score}/100) — high risk setup."

        return {
            "summary": summary,
            "strengths": strengths[:4],
            "drags": drags[:4],
            "gated": gated,
        }

    def _determine_holding_duration(self, score: float, p3: Dict[str, Any], p5: Dict[str, Any]):
        if score >= 80.0:
            return "2 - 6 Weeks (Swing Momentum Run)", "SWING_RUN"
        elif score >= 65.0:
            return "5 - 15 Trading Sessions (Pivot Breakout)", "PIVOT_BURST"
        else:
            return "1 - 3 Days / Watchlist", "SHORT_MOMENTUM"


# Global singleton
confluence_engine = ConfluenceEngine()
