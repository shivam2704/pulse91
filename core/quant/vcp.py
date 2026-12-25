"""
pulse91/core/quant/vcp.py
Mark Minervini Volatility Contraction Pattern (VCP),
8-Point Trend Template, and William O'Neil CANSLIM Engine for Indian Equities.
Calculated mathematically from real daily OHLCV candlestick data and live regime/fundamentals.
"""

from typing import Dict, Any, List, Optional


class MinerviniVCPEngine:
    """
    Implements Mark Minervini's Volatility Contraction Pattern (VCP)
    and 8-Point Stage 2 Trend Template using authentic exchange data.
    """

    def evaluate_trend_template(
        self,
        ltp: float,
        indicators: Dict[str, Any],
        rs_rank_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Minervini 8-Point Trend Template evaluated on real exchange metrics:
        1. Price > 150-day SMA & 200-day SMA
        2. 150-day SMA > 200-day SMA
        3. 200-day SMA trending up (comparing current 200-DMA vs 20 trading days ago)
        4. 50-day SMA > 150-day SMA & 200-day SMA
        5. Price > 50-day SMA
        6. Price >= 30% above 52-week low
        7. Price within 25% of 52-week high
        8. Cross-sectional Relative Strength Rank >= 70
        """
        bars_count = int(indicators.get("bars_count") or 0)
        ma50 = indicators.get("ma50")
        ma150 = indicators.get("ma150")
        ma200 = indicators.get("ma200")
        ma200_prev20 = indicators.get("ma200_prev20")
        low_52w = indicators.get("low_52w", ltp)
        high_52w = indicators.get("high_52w", ltp)

        pct_above_low = indicators.get(
            "pct_above_52w_low",
            round(((ltp - low_52w) / max(1.0, low_52w)) * 100, 1) if ltp and low_52w else 0.0,
        )
        pct_from_high = indicators.get(
            "pct_from_52w_high",
            round(((high_52w - ltp) / max(1.0, high_52w)) * 100, 1) if ltp and high_52w else 0.0,
        )

        # Require genuine history for long-term MA criteria (no fake ma200 = ma50 collapse)
        has_200 = bars_count >= 200 and ma200 is not None and ma200 > 0
        has_150 = bars_count >= 150 and ma150 is not None and ma150 > 0
        has_50 = bars_count >= 50 and ma50 is not None and ma50 > 0

        # IBD-style raw RS score fallback (0.4*R3 + 0.2*R6 + 0.2*R9 + 0.2*R12)
        ibd_raw = indicators.get("ibd_rs_raw")
        if rs_rank_override is not None:
            rs_rank = int(max(1, min(99, rs_rank_override)))
            rs_source = "CROSS_SECTIONAL"
        elif ibd_raw is not None:
            # Map raw alpha vs Nifty/absolute conservatively into 1-99 until cross-sectional pass overrides
            rs_rank = int(max(1, min(99, round(50 + float(ibd_raw) * 1.2))))
            rs_source = "SINGLE_STOCK_APPROX"
        else:
            rs_rank = 50
            rs_source = "UNAVAILABLE"

        c1 = bool(has_150 and has_200 and ltp > ma150 and ltp > ma200)
        c2 = bool(has_150 and has_200 and ma150 > ma200)
        c3 = bool(has_200 and ma200_prev20 is not None and ma200 > ma200_prev20)
        c4 = bool(has_50 and has_150 and has_200 and ma50 > ma150 and ma50 > ma200)
        c5 = bool(has_50 and ltp > ma50)
        c6 = bool(bars_count >= 60 and pct_above_low >= 30.0)
        c7 = bool(bars_count >= 60 and pct_from_high <= 25.0)
        c8 = bool(bars_count >= 60 and rs_rank >= 70)

        criteria = {
            "c1_price_above_150_200": c1,
            "c2_150_above_200": c2,
            "c3_200_trending_up": c3,
            "c4_50_above_150_200": c4,
            "c5_price_above_50": c5,
            "c6_price_30pct_above_52w_low": c6,
            "c7_price_within_25pct_52w_high": c7,
            "c8_rs_rank_above_70": c8,
        }

        passed_count = sum(1 for v in criteria.values() if v)
        # Strict Stage 2: all 8 criteria (or 7/8 with price > 50/200 and 200-DMA not falling)
        is_stage_2 = bool(has_200 and passed_count >= 7 and c1 and c5)

        return {
            "is_stage_2_uptrend": is_stage_2,
            "passed_criteria_count": f"{passed_count}/8",
            "rs_rank": rs_rank,
            "rs_rank_source": rs_source,
            "ibd_rs_raw": round(float(ibd_raw), 2) if ibd_raw is not None else None,
            "pct_above_52w_low": pct_above_low,
            "pct_from_52w_high": pct_from_high,
            "ema_50": round(ma50, 2) if ma50 is not None else None,
            "ema_150": round(ma150, 2) if ma150 is not None else None,
            "ema_200": round(ma200, 2) if ma200 is not None else None,
            "ma200_slope_pct": indicators.get("ma200_slope_pct"),
            "has_full_history": has_200,
            "criteria_breakdown": criteria,
        }

    def detect_vcp_pattern(
        self,
        symbol: str,
        ltp: float,
        candles: List[Dict[str, Any]],
        indicators: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Detects Mark Minervini Volatility Contraction Pattern (VCP) from real candle swings:
        Calculates progressive contraction depths and tests volume dry-up on the right side.
        Rejects flat/dead low-volatility stocks so they don't masquerade as tight VCP bases.
        """
        if len(candles) < 30 or ltp <= 0:
            return {
                "is_vcp": False,
                "pattern_name": "Insufficient Historical Bars",
                "contractions": "N/A",
                "contraction_count": 0,
                "pivot_buy_point": round(ltp * 1.02, 2) if ltp > 0 else 0.0,
                "distance_to_pivot_pct": 2.0,
                "volume_dryup_pct": "N/A",
                "execution_state": "INSUFFICIENT_DATA",
                "vcp_score": 0.0,
            }

        atr_pct = float(indicators.get("atr_pct") or 0.0)
        if atr_pct < 0.75 or float(indicators.get("flat_days_ratio_20") or 0.0) >= 0.45:
            return {
                "is_vcp": False,
                "pattern_name": "Low Activity / Flat Range (Not VCP)",
                "contractions": "Flat",
                "contraction_count": 0,
                "pivot_buy_point": round(ltp * 1.02, 2),
                "distance_to_pivot_pct": 2.0,
                "volume_dryup_pct": "Illiquid / Low Volatility",
                "execution_state": "INACTIVE",
                "vcp_score": 20.0,
            }

        highs = [c["high"] for c in candles[-60:]]
        lows = [c["low"] for c in candles[-60:]]
        vols = [c["volume"] for c in candles[-60:]]

        max_h = max(highs)
        recent_h = max(highs[-15:])
        recent_l = min(lows[-15:])

        # Real swing depths
        c1_depth = round(((max_h - min(lows)) / max(1.0, max_h)) * 100, 1)
        c2_depth = round(((recent_h - recent_l) / max(1.0, recent_h)) * 100, 1)
        c3_depth = round(((recent_h - ltp) / max(1.0, recent_h)) * 100, 1)

        # Volume contraction: average volume of last 5 days vs past 50-day average
        avg_vol50 = sum(vols) / len(vols) if vols else 1.0
        recent_vol5 = sum(vols[-5:]) / 5.0 if len(vols) >= 5 else avg_vol50
        vol_ratio = recent_vol5 / max(1.0, avg_vol50)

        ma50 = indicators.get("ma50")
        above_ma50 = ma50 is not None and ltp >= ma50 * 0.96

        # Require genuine prior volatility contraction (c1 >= 5%) so flat lines don't pass
        is_contracting = c1_depth >= 5.0 and c1_depth > c2_depth and (c2_depth > c3_depth or c2_depth <= 12.0)
        is_tight = c1_depth >= 5.0 and c2_depth <= 16.0 and 0.0 <= c3_depth <= 8.0
        has_vcp = (is_contracting or is_tight) and above_ma50

        pivot_point = round(recent_h * 1.005, 2)
        dist_to_pivot = round(((pivot_point - ltp) / ltp) * 100, 2) if ltp > 0 else 0.0
        vol_dryup_pct = round(max(0.0, (1.0 - vol_ratio) * 100), 1)

        if has_vcp:
            contractions_str = f"-{c1_depth}% ➔ -{c2_depth}% ➔ -{max(1.0, c3_depth)}%"
            return {
                "is_vcp": True,
                "pattern_name": "Minervini Volatility Contraction Pattern (VCP)",
                "contractions": contractions_str,
                "contraction_count": 3 if c1_depth > c2_depth else 2,
                "pivot_buy_point": pivot_point,
                "distance_to_pivot_pct": dist_to_pivot,
                "volume_dryup_pct": f"{vol_dryup_pct}% Below 50-DMA Volume (Tight Base)" if vol_ratio < 1.0 else "Elevated Volume Near Pivot",
                "execution_state": "PRE_BREAKOUT_READY" if dist_to_pivot <= 3.5 else "BASE_CONSOLIDATION",
                "vcp_score": round(min(98.0, 76.0 + (12.0 if is_tight else 6.0) + (10.0 if vol_ratio < 0.85 else 4.0 if vol_ratio < 1.0 else 0.0)), 1),
            }
        return {
            "is_vcp": False,
            "pattern_name": "Consolidation Base",
            "contractions": f"-{c1_depth}% Drawdown",
            "contraction_count": 1,
            "pivot_buy_point": pivot_point,
            "distance_to_pivot_pct": dist_to_pivot,
            "volume_dryup_pct": "Normal Trading Volume",
            "execution_state": "DEVELOPING",
            "vcp_score": 45.0,
        }

    def evaluate_canslim(
        self,
        profile: Dict[str, Any],
        indicators: Dict[str, Any],
        regime: Optional[Dict[str, Any]] = None,
        shareholding: Optional[Dict[str, Any]] = None,
        rs_rank: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        William O'Neil CANSLIM 7-Factor Composite Score calculated from real data:
        C - Current Quarterly Earnings YoY (separate from annual!)
        A - Annual / TTM Earnings Growth
        N - New 52-Week High Proximity
        S - Supply / Demand (Volume Breakout on Up Day)
        L - Leader vs Laggard (Real Stage 2 / RS Rank)
        I - Institutional Sponsorship (Real FII + DII holding & QoQ Δ when available)
        M - Market Direction (Dynamic Nifty regime — NEVER hardcoded!)
        """
        regime = regime or {}
        shareholding = shareholding or {}

        qtr_pat = profile.get("pat_growth_qtr_yoy")
        ann_pat = profile.get("pat_growth_yoy")
        if qtr_pat is None:
            qtr_pat = ann_pat

        # C: Quarterly EPS / PAT YoY (max 15)
        if qtr_pat is None:
            c_score = 4
        elif qtr_pat >= 25.0:
            c_score = 15
        elif qtr_pat >= 12.0:
            c_score = 11
        elif qtr_pat >= 0.0:
            c_score = 6
        else:
            c_score = 0

        # A: Annual / TTM PAT Growth (max 15)
        if ann_pat is None:
            a_score = 4
        elif ann_pat >= 20.0:
            a_score = 15
        elif ann_pat >= 10.0:
            a_score = 11
        elif ann_pat >= 0.0:
            a_score = 6
        else:
            a_score = 0

        # N: Price within 15% of 52-week high (only if stock has real activity!)
        bars_count = int(indicators.get("bars_count") or 0)
        atr_pct = float(indicators.get("atr_pct") or 0.0)
        pct_from_high = float(indicators.get("pct_from_52w_high") or 100.0)
        if bars_count < 60 or atr_pct < 0.75:
            n_score = 3
        elif pct_from_high <= 15.0:
            n_score = 15
        elif pct_from_high <= 25.0:
            n_score = 10
        else:
            n_score = 4

        # S: Volume expansion (requires up-move so down-volume spikes aren't rewarded)
        vol_surge = float(indicators.get("vol_surge") or 0.0)
        day_chg = float(indicators.get("day_change_pct") or 0.0)
        if vol_surge >= 1.5 and day_chg > 0:
            s_score = 14
        elif vol_surge >= 1.0 and day_chg >= 0:
            s_score = 10
        else:
            s_score = 4

        # L: Stage 2 Leader (requires genuine ma200 or strong RS rank)
        ma50 = indicators.get("ma50")
        ma200 = indicators.get("ma200")
        is_stage_2 = bool(ma50 and ma200 and ma50 > ma200)
        if is_stage_2 and (rs_rank is None or rs_rank >= 70):
            l_score = 14
        elif is_stage_2:
            l_score = 10
        else:
            l_score = 4

        # I: Real Institutional Sponsorship (FII+DII % and QoQ delta)
        if shareholding.get("available"):
            inst_pct = float(shareholding.get("inst_pct") or 0.0)
            inst_delta = shareholding.get("inst_delta_qoq")
            if inst_pct >= 20.0 and (inst_delta is None or inst_delta >= 0):
                i_score = 14
            elif inst_pct >= 10.0:
                i_score = 10
            elif inst_pct >= 3.0:
                i_score = 6
            else:
                i_score = 1  # Promoter + Public only!
            inst_label = f"FII+DII: {inst_pct:.1f}%" + (f" ({inst_delta:+.2f}% QoQ)" if inst_delta is not None else "")
        else:
            up_down_ratio = float(indicators.get("up_down_vol_ratio") or 0.0)
            i_score = 7 if up_down_ratio >= 1.3 else (4 if up_down_ratio >= 1.0 else 2)
            inst_label = f"Up/Down Vol: {up_down_ratio:.2f}x (SH N/A)"

        # M: Dynamic Market Direction (max 13, total max = 100)
        if regime.get("is_market_bullish") is True:
            m_score = 13
        elif regime.get("is_market_bullish") is False:
            m_score = 3
        else:
            m_score = 6

        composite_score = round(min(100.0, c_score + a_score + n_score + s_score + l_score + i_score + m_score), 1)
        grade = (
            "Exceptional (Top Growth)"
            if composite_score >= 85
            else ("Strong CANSLIM" if composite_score >= 70 else ("Moderate" if composite_score >= 50 else "Weak"))
        )

        q_eps_str = f"{qtr_pat:+.1f}%" if qtr_pat is not None else "N/A"
        ann_str = f"TTM PAT {ann_pat:+.1f}%" if ann_pat is not None else "Annual PAT N/A"

        return {
            "canslim_composite_score": composite_score,
            "canslim_grade": grade,
            "quarterly_eps_growth": q_eps_str,
            "annual_consistency": ann_str,
            "rs_leadership": "Stage 2 Leader" if is_stage_2 else "Non-Stage-2 / Base",
            "institutional_accumulation": inst_label,
        }

    def detect_stockbee_episodic_pivot(
        self,
        symbol: str,
        ltp: float,
        candles: List[Dict[str, Any]],
        indicators: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Pradeep Bonde (Stockbee) Episodic Pivot & Momentum Burst:
        Detects true price gap-up (>=2.0%) on heavy volume (>=2.0x 20-DMA) with adequate liquidity.
        """
        has_ep = False
        if len(candles) >= 3:
            curr = candles[-1]
            prev = candles[-2]
            if prev["close"] > 0:
                gap = (curr["open"] - prev["close"]) / prev["close"]
                vol_mult = float(indicators.get("vol_surge") or 0.0)
                adtv_cr = float(indicators.get("adtv_20_cr") or 0.0)
                if gap >= 0.02 and vol_mult >= 2.0 and adtv_cr >= 2.0:
                    has_ep = True

        vol_surge = float(indicators.get("vol_surge") or 0.0)
        atr = float(indicators.get("atr") or (ltp * 0.02))
        return {
            "has_episodic_pivot": has_ep,
            "setup_type": "Stockbee Episodic Pivot (EP)" if has_ep else "Standard Momentum Base",
            "catalyst_impact": "Gap-Up on Institutional Volume" if has_ep else "Trend Continuation",
            "volume_multiple": f"{vol_surge:.2f}x 20-DMA Volume",
            "recommended_stop": round(ltp - (atr * 1.5), 2) if ltp > 0 else 0.0,
        }


# Global singleton
minervini_vcp_engine = MinerviniVCPEngine()
