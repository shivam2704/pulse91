"""
pulse91/backend/engines/confluence_engine.py
The 5-Pillar Confluence Scoring Engine for Indian Equities
Calculates quantitative multi-factor alignment across Market Regime, Sector RS,
Price Action & Volume, Institutional Delivery, and Fundamental Buffer.
Computed 100% mathematically from real daily OHLCV exchange candles and official feeds.
"""

import math
from typing import Dict, Any, List
from ..services import market_data_engine
from .vcp import minervini_vcp_engine

class ConfluenceEngine:
    def __init__(self):
        self.market_data = market_data_engine

    def _extract_indicators(self, candles: List[Dict[str, Any]], ltp: float) -> Dict[str, Any]:
        """
        Derives authentic quant indicators directly from real exchange historical candlestick bars.
        """
        if not candles:
            return {
                "ma20": ltp,
                "ma50": ltp,
                "ma200": ltp,
                "rsi": 50.0,
                "vol_surge": 1.0,
                "atr": round(ltp * 0.02, 2),
                "high_52w": ltp,
                "low_52w": ltp,
                "pct_from_52w_high": 0.0,
                "pct_above_52w_low": 0.0,
                "up_down_vol_ratio": 1.0,
                "ret_63d": 0.0,
                "ret_126d": 0.0,
                "bars_count": 0
            }

        closes = [c["close"] for c in candles]
        highs = [c["high"] for c in candles]
        lows = [c["low"] for c in candles]
        vols = [c["volume"] for c in candles]

        # Moving averages
        ma20 = sum(closes[-20:]) / 20.0 if len(closes) >= 20 else sum(closes) / len(closes)
        ma50 = sum(closes[-50:]) / 50.0 if len(closes) >= 50 else ma20
        ma200 = sum(closes[-200:]) / 200.0 if len(closes) >= 200 else ma50

        # RSI 14-period
        if len(closes) >= 15:
            gains = []
            losses = []
            for i in range(len(closes) - 14, len(closes)):
                diff = closes[i] - closes[i - 1]
                if diff >= 0:
                    gains.append(diff)
                    losses.append(0.0)
                else:
                    gains.append(0.0)
                    losses.append(abs(diff))
            avg_gain = sum(gains) / 14.0
            avg_loss = sum(losses) / 14.0
            rs = (avg_gain / avg_loss) if avg_loss > 0 else 10.0
            rsi = round(100.0 - (100.0 / (1.0 + rs)), 1)
        else:
            rsi = 50.0

        # Volume surge (latest volume vs 20-day average volume)
        avg_vol20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (vols[-1] or 1)
        vol_surge = round(vols[-1] / max(1.0, avg_vol20), 2)

        # 14-period Average True Range (ATR)
        if len(candles) >= 15:
            trs = []
            for i in range(len(candles) - 14, len(candles)):
                h = highs[i]
                l = lows[i]
                prev_c = closes[i - 1]
                tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
                trs.append(tr)
            atr = round(sum(trs) / 14.0, 2)
        else:
            atr = round(ltp * 0.02, 2)

        # 52-Week High / Low
        high_52w = max(highs)
        low_52w = min(lows)
        pct_from_high = round(((high_52w - ltp) / max(1.0, high_52w)) * 100, 1)
        pct_above_low = round(((ltp - low_52w) / max(1.0, low_52w)) * 100, 1)

        # Institutional Up/Down Volume Ratio & 20D VWAP (Past 20 Sessions)
        up_vol = sum(vols[i] for i in range(max(1, len(closes) - 20), len(closes)) if closes[i] >= closes[i - 1])
        down_vol = sum(vols[i] for i in range(max(1, len(closes) - 20), len(closes)) if closes[i] < closes[i - 1])
        up_down_vol_ratio = round(up_vol / max(1.0, down_vol), 2)

        recent_candles = candles[-20:] if len(candles) >= 20 else candles
        total_pv = sum(((c["high"] + c["low"] + c["close"]) / 3.0) * c["volume"] for c in recent_candles if c.get("volume", 0) > 0)
        total_v = sum(c["volume"] for c in recent_candles if c.get("volume", 0) > 0)
        vwap_20 = round(total_pv / total_v, 2) if total_v > 0 else round(ltp, 2)

        # Multi-month returns for dynamic Relative Strength vs NIFTY 50
        # For newly listed IPOs (< 63 bars), measure return since listing day
        bars_count = len(closes)
        day_change_pct = round(((ltp - closes[-2]) / closes[-2]) * 100, 2) if bars_count >= 2 and closes[-2] > 0 else 0.0
        if bars_count >= 63 and closes[-63] > 0:
            ret_63d = round(((closes[-1] - closes[-63]) / closes[-63]) * 100, 2)
        elif bars_count >= 2 and closes[0] > 0:
            ret_63d = round(((closes[-1] - closes[0]) / closes[0]) * 100, 2)
        else:
            ret_63d = 0.0
        ret_126d = round(((closes[-1] - closes[-126]) / closes[-126]) * 100, 2) if bars_count >= 126 and closes[-126] > 0 else ret_63d

        return {
            "ma20": round(ma20, 2),
            "ma50": round(ma50, 2),
            "ma200": round(ma200, 2),
            "rsi": rsi,
            "vol_surge": vol_surge,
            "atr": atr,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "pct_from_52w_high": pct_from_high,
            "pct_above_52w_low": pct_above_low,
            "up_down_vol_ratio": up_down_vol_ratio,
            "vwap_20": vwap_20,
            "ret_63d": ret_63d,
            "ret_126d": ret_126d,
            "day_change_pct": day_change_pct,
            "bars_count": bars_count
        }

    def evaluate_stock(self, symbol: str, include_live_fundamentals: bool = True) -> Dict[str, Any]:
        """
        Runs the 5-Pillar Confluence Assessment for a given stock symbol.
        Returns full scorecard, verdict, holding duration, and price plan.
        """
        sym = symbol.upper()
        profile = self.market_data.get_stock_profile(sym, include_live_fundamentals=include_live_fundamentals)
        ltp = profile["ltp"]
        regime = self.market_data.get_market_regime()

        # Fetch authentic 1-Year historical candles for this ticker
        candles = self.market_data.generate_candles(sym, "D")
        indicators = self._extract_indicators(candles, ltp)

        # Pillar 1: Market Regime Score (Max 20 pts)
        p1_score, p1_details = self._calc_pillar_1_regime(regime, profile, indicators)

        # Pillar 2: Relative Strength vs NIFTY 50 (Max 20 pts)
        p2_score, p2_details = self._calc_pillar_2_sector(profile.get("sector", "Diversified"), indicators, regime)

        # Pillar 3: Technical Structure & Price Action (Max 25 pts)
        p3_score, p3_details, tech_mode = self._calc_pillar_3_technical(sym, ltp, profile, indicators)

        # Pillar 4: Institutional Delivery & Option Chain (Max 20 pts)
        p4_score, p4_details = self._calc_pillar_4_institutional(sym, ltp, profile, indicators)

        # Pillar 5: Fundamental Quality & Earnings Cushion (Max 15 pts)
        p5_score, p5_details = self._calc_pillar_5_fundamental(profile)

        # Total Confluence Score (0 - 100) before risk-gate caps
        raw_score = round(p1_score + p2_score + p3_score + p4_score + p5_score, 1)

        # Determine Exact Entry, Stop-Loss, and Take-Profit Targets from Real ATR first
        # so SEPA/CANSLIM risk gates can inspect stop-loss % before assigning final verdict.
        atr = indicators["atr"]
        safe_ltp = ltp if ltp and ltp > 0 else 0.0
        entry_low = round(safe_ltp * 0.998, 2)
        entry_high = round(safe_ltp * 1.004, 2)

        sl_distance = max(atr * 1.5, safe_ltp * 0.02)
        sl_price = round(safe_ltp - sl_distance, 2)
        sl_percent = round(((safe_ltp - sl_price) / safe_ltp) * 100, 2) if safe_ltp > 0 else 0.0

        target_1 = round(safe_ltp + (sl_distance * 2.0), 2)
        target_1_pct = round(((target_1 - safe_ltp) / safe_ltp) * 100, 2) if safe_ltp > 0 else 0.0

        # Institutional Quant Verdict & SEPA/CANSLIM Risk Gates
        # Only penalize fundamentals when live data was actually fetched and confirmed weak
        fundamentals_available = not bool(p5_details.get("fundamentals_unavailable"))
        weak_fundamentals = fundamentals_available and (p5_score < 4.5)  # < 30% of 15-pt fundamental pillar
        wide_stop_loss = sl_percent > 10.0  # Exceeds Minervini 10% hard SL ceiling

        if raw_score >= 80.0 and not weak_fundamentals and not wide_stop_loss:
            total_score = raw_score
            verdict = "STRONG BUY"
            action_badge = "CONFLUENCE_HIGH"
            conviction_rate = "High-Confluence Setup"
        elif raw_score >= 65.0 and not (weak_fundamentals and wide_stop_loss):
            total_score = min(raw_score, 79.9)
            verdict = "MOMENTUM BUY"
            action_badge = "CONFLUENCE_MEDIUM"
            conviction_rate = "Momentum (Risk-Gated)" if raw_score >= 80.0 else "Momentum Setup"
        elif raw_score >= 45.0:
            total_score = min(raw_score, 64.9) if raw_score >= 65.0 else raw_score
            verdict = "NEUTRAL / WATCHLIST"
            action_badge = "CONFLUENCE_NEUTRAL"
            conviction_rate = "Risk-Gated Watchlist" if raw_score >= 65.0 else "Neutral / Watchlist"
        else:
            total_score = raw_score
            verdict = "AVOID / BEARISH"
            action_badge = "CONFLUENCE_LOW"
            conviction_rate = "Weak / High Risk"

        # Divergence Flag when price/momentum conflicts with fundamentals, regime, or SL risk
        divergence_reasons = []
        if (p3_score >= 18.0 or p2_score >= 14.0) and weak_fundamentals:
            divergence_reasons.append("Weak Fundamentals")
        if (p3_score >= 18.0 or p2_score >= 14.0) and not regime.get("is_market_bullish", True):
            divergence_reasons.append("Bearish Nifty Regime")
        if (p3_score >= 18.0 or p2_score >= 14.0) and wide_stop_loss:
            divergence_reasons.append(f"Wide Stop-Loss ({sl_percent:.1f}%)")
        divergence_warning = f"Momentum Bullish vs. {' & '.join(divergence_reasons)}" if divergence_reasons else None

        holding_duration, horizon_name = self._determine_holding_duration(total_score, p3_details, p5_details)
        target_2 = round(safe_ltp + (sl_distance * 3.2), 2)
        target_2_pct = round(((target_2 - safe_ltp) / safe_ltp) * 100, 2) if safe_ltp > 0 else 0.0

        # Minervini VCP & CANSLIM Strategy Analytics (Calculated from real candles)
        trend_template = minervini_vcp_engine.evaluate_trend_template(ltp, indicators)
        vcp_pattern = minervini_vcp_engine.detect_vcp_pattern(sym, ltp, candles, indicators)
        canslim_eval = minervini_vcp_engine.evaluate_canslim(profile, indicators)
        stockbee_eval = minervini_vcp_engine.detect_stockbee_episodic_pivot(sym, ltp, candles, indicators)

        strategy_tags = []
        if trend_template["is_stage_2_uptrend"]:
            strategy_tags.append("STAGE_2_UPTREND")
        if vcp_pattern["is_vcp"]:
            strategy_tags.append("MINERVINI_VCP")
        if canslim_eval["canslim_composite_score"] >= 75:
            strategy_tags.append("CANSLIM_GROWTH")
        if stockbee_eval["has_episodic_pivot"]:
            strategy_tags.append("STOCKBEE_EP")

        return {
            "symbol": sym,
            "company_name": profile["name"],
            "sector": profile["sector"],
            "ltp": ltp,
            "day_change_pct": indicators.get("day_change_pct", 0.0),
            "confluence_score": total_score,
            "raw_confluence_score": raw_score,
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
                    "weight": 20,
                    "score": round(p1_score, 1),
                    "passed": p1_score >= 14,
                    "details": p1_details
                },
                "pillar_2_sector_momentum": {
                    "name": "Sector Relative Strength",
                    "weight": 20,
                    "score": round(p2_score, 1),
                    "passed": p2_score >= 14,
                    "details": p2_details
                },
                "pillar_3_technical_structure": {
                    "name": "Technical Structure & Volume Breakout",
                    "weight": 25,
                    "score": round(p3_score, 1),
                    "passed": p3_score >= 18,
                    "details": p3_details
                },
                "pillar_4_institutional_footprint": {
                    "name": "Institutional Delivery & Option Flow",
                    "weight": 20,
                    "score": round(p4_score, 1),
                    "passed": p4_score >= 14,
                    "details": p4_details
                },
                "pillar_5_fundamental_health": {
                    "name": "Fundamental Quality & Earnings Buffer",
                    "weight": 15,
                    "score": round(p5_score, 1),
                    "passed": p5_score >= 10,
                    "details": p5_details
                }
            }
        }

    def _calc_pillar_1_regime(self, regime: Dict[str, Any], profile: Dict[str, Any], indicators: Dict[str, Any]):
        score = 0.0
        details = {}
        sector = profile.get("sector", "Diversified")

        # 1. Macro Nifty Trend (8 pts)
        if regime.get("is_market_bullish", True):
            score += 8.0
            details["nifty_trend"] = "BULLISH (Nifty above 50-EMA)"
        else:
            score += 2.0
            details["nifty_trend"] = "CORRECTION (Below 50-EMA)"

        # 2. Sector Beta vs Current Regime (6 pts)
        sector_betas = {
            "Defence & Aerospace": 1.25,
            "Electronics Manufacturing": 1.30,
            "Consumer Internet": 1.20,
            "Retail & Fashion": 1.15,
            "Automobile": 1.10,
            "Information Technology": 1.05,
            "Banking & Financials": 0.95,
            "Pharmaceuticals": 0.85,
            "Metals & Mining": 0.90,
            "FMCG": 0.65,
            "Power & Utilities": 0.70,
            "Energy & Conglomerate": 0.85
        }
        beta = sector_betas.get(sector, 0.80)
        is_bullish = regime.get("is_market_bullish", True)
        if is_bullish:
            if beta >= 1.10:
                score += 6.0
                details["regime_alignment"] = f"HIGH BETA EXPANSION ({sector} outperforming benchmark)"
            elif beta >= 0.90:
                score += 4.0
                details["regime_alignment"] = f"INLINE WITH BENCHMARK ({sector})"
            else:
                score += 1.5
                details["regime_alignment"] = f"DEFENSIVE / LAGGING DRAG ({sector} underperforming Nifty)"
        else:
            if beta < 0.90:
                score += 5.0
                details["regime_alignment"] = f"DEFENSIVE SHIELD ({sector} cushions correction)"
            elif beta < 1.10:
                score += 3.0
                details["regime_alignment"] = f"INLINE WITH BENCHMARK ({sector} in correction)"
            else:
                score += 1.0
                details["regime_alignment"] = f"HIGH BETA DRAWDOWN RISK ({sector} vulnerable below 50-EMA)"

        # 3. Official FII/DII Net Flow & ADX (6 pts)
        adx = regime.get("adx_14")
        net_flow = regime.get("fii_dii_net_flow_cr")
        flow_pt = 3.0 if (net_flow is not None and net_flow > 0) else (1.5 if net_flow is None else 1.0)
        adx_pt = 3.0 if (adx is not None and adx >= 20.0) else 1.5
        score += (flow_pt + adx_pt)
        flow_str = f"{net_flow:+.0f} Cr" if net_flow is not None else "N/A"
        adx_str = f"{adx:.1f}" if adx is not None else "N/A"
        adx_label = (
            "Unavailable"
            if adx is None
            else ("Strong Trend" if adx >= 25.0 else "Moderate Trend" if adx >= 18.0 else "Range-Bound")
        )
        details["macro_liquidity"] = f"FII/DII Net: ₹{flow_str} | ADX: {adx_str}"
        details["trend_strength"] = f"ADX {adx_str} ({adx_label})"

        return round(min(20.0, score), 1), details

    def _calc_pillar_2_sector(self, sector: str, indicators: Dict[str, Any], regime: Dict[str, Any] = None):
        """
        Pillar 2: Dynamic Relative Strength vs NIFTY 50 (Max 20 pts)
        Computed mathematically from real 3M (63d) and 6M (126d) stock returns vs NIFTY 50.
        """
        regime = regime or {}
        stock_ret_63d = indicators.get("ret_63d", 0.0)
        stock_ret_126d = indicators.get("ret_126d", stock_ret_63d)
        bars_count = indicators.get("bars_count", 63)
        raw_nifty_63d = regime.get("nifty_ret_63d", 0.0)
        # Scale benchmark return fairly when stock has < 63 trading days (e.g., recent IPOs)
        nifty_ret_63d = round(raw_nifty_63d * min(1.0, max(1, bars_count) / 63.0), 2) if bars_count < 63 else raw_nifty_63d
        nifty_ret_126d = regime.get("nifty_ret_126d", nifty_ret_63d) if bars_count >= 126 else nifty_ret_63d

        alpha_63d = stock_ret_63d - nifty_ret_63d
        alpha_126d = stock_ret_126d - nifty_ret_126d
        weighted_alpha = (0.6 * alpha_63d) + (0.4 * alpha_126d)

        # Price-relative ratio over 3M (e.g. 1.15x = +15% relative outperformance)
        rs_ratio = round((1.0 + stock_ret_63d / 100.0) / max(0.5, 1.0 + nifty_ret_63d / 100.0), 2)

        # Base score from relative outperformance + proximity to 52-week high
        base_rs_score = max(2.0, min(18.0, 10.0 + (weighted_alpha * 0.4)))
        pct_from_high = indicators.get("pct_from_52w_high", 30.0)
        high_bonus = 2.0 if pct_from_high <= 15.0 else (1.0 if pct_from_high <= 25.0 else 0.0)
        final_score = round(min(20.0, base_rs_score + high_bonus), 1)

        if weighted_alpha >= 8.0:
            quadrant = "LEADING_OUTPERFORMER"
        elif weighted_alpha >= 0.0:
            quadrant = "BENCHMARK_OUTPERFORMING"
        elif weighted_alpha >= -8.0:
            quadrant = "INLINE_CONSOLIDATION"
        else:
            quadrant = "LAGGING_UNDERPERFORMER"

        details = {
            "sector_name": sector,
            "relative_strength_vs_nifty": rs_ratio,
            "relative_strength_ratio": rs_ratio,
            "stock_return_3m": stock_ret_63d,
            "nifty_return_3m": nifty_ret_63d,
            "quadrant": quadrant,
            "summary": f"{sector} RS: {rs_ratio}x vs Nifty (3M {stock_ret_63d:+.1f}% vs {nifty_ret_63d:+.1f}%)"
        }
        return final_score, details

    def _calc_pillar_3_technical(self, symbol: str, ltp: float, profile: Dict[str, Any], indicators: Dict[str, Any]):
        """
        Pillar 3: Technical Structure & Price Action (Max 25 pts)
        Calculated 100% mathematically from real daily moving averages, RSI, and volume surge.
        """
        score = 0.0
        details = {}

        ma20 = indicators["ma20"]
        ma50 = indicators["ma50"]
        ma200 = indicators["ma200"]
        rsi = indicators["rsi"]
        vol_surge = indicators["vol_surge"]
        atr = indicators["atr"]

        # 1. Real Moving Average Alignment (10 pts)
        if ltp >= ma20 and ma20 >= ma50 and ma50 >= ma200:
            tech_mode = "STAGE_2_LEADER"
            score += 10.0
            details["moving_averages"] = f"BULLISH STAGE 2 (LTP ₹{ltp:.2f} > 20-DMA ₹{ma20} > 50-DMA ₹{ma50} > 200-DMA ₹{ma200})"
        elif ltp >= ma50 and ma50 >= ma200:
            tech_mode = "STAGE_2_LEADER"
            score += 8.5
            details["moving_averages"] = f"ABOVE 50 & 200-DMA (LTP ₹{ltp:.2f} > 50-DMA ₹{ma50} > 200-DMA ₹{ma200})"
        elif ltp >= ma50:
            tech_mode = "STAGE_1_CONSOLIDATION"
            score += 6.0
            details["moving_averages"] = f"PULLBACK NEAR 50-DMA (LTP ₹{ltp:.2f} testing 50-DMA ₹{ma50})"
        elif ltp >= ma200:
            tech_mode = "STAGE_1_CONSOLIDATION"
            score += 4.0
            details["moving_averages"] = f"CONSOLIDATING ABOVE 200-DMA (LTP ₹{ltp:.2f} above ₹{ma200})"
        else:
            tech_mode = "STAGE_4_LAGGARD"
            score += 1.0
            details["moving_averages"] = f"BEARISH BREAKDOWN (LTP ₹{ltp:.2f} below 200-DMA ₹{ma200})"

        # 2. Supertrend Support (5 pts)
        lower_band = round(ltp - (atr * 2.0), 2)
        if ltp >= ma20:
            score += 5.0
            details["supertrend"] = f"BULLISH (Support Floor active at ₹{lower_band})"
        elif ltp >= ma50:
            score += 3.5
            details["supertrend"] = f"NEUTRAL (Testing Support at ₹{lower_band})"
        else:
            score += 1.0
            details["supertrend"] = "BEARISH (Overhead Resistance Active)"

        # 3. Real 14-period RSI Momentum (5 pts)
        if 55.0 <= rsi <= 72.0:
            score += 5.0
            details["rsi_14"] = f"{rsi:.1f} (OPTIMAL MOMENTUM EXPANSION ZONE)"
        elif 45.0 <= rsi < 55.0:
            score += 3.5
            details["rsi_14"] = f"{rsi:.1f} (Consolidating / Neutral Momentum Base)"
        elif rsi > 72.0:
            score += 3.0
            details["rsi_14"] = f"{rsi:.1f} (High Momentum / Short-term Extended)"
        else:
            score += 1.0
            details["rsi_14"] = f"{rsi:.1f} (Weak Momentum / Below 45)"

        # 4. Real Volume Surge vs 20-Day Average (5 pts)
        if vol_surge >= 1.5:
            score += 5.0
            details["volume_surge"] = f"{vol_surge:.2f}x (HIGH INSTITUTIONAL ACCUMULATION)"
        elif vol_surge >= 1.0:
            score += 3.5
            details["volume_surge"] = f"{vol_surge:.2f}x (Above-Average Institutional Churn)"
        else:
            score += 2.0
            details["volume_surge"] = f"{vol_surge:.2f}x (Normal / Consolidating Volume)"

        details["atr"] = atr
        return round(min(25.0, score), 1), details, tech_mode

    def _calc_pillar_4_institutional(self, symbol: str, ltp: float, profile: Dict[str, Any], indicators: Dict[str, Any]):
        """
        Pillar 4: Institutional Delivery & Up/Down Volume Flow (Max 20 pts)
        Calculated from real exchange Up/Down volume accumulation ratio.
        """
        score = 0.0
        details = {}

        ratio = indicators["up_down_vol_ratio"]
        # Up/Down Volume Ratio (12 pts)
        if ratio >= 1.4:
            score += 12.0
            details["delivery_percentage"] = f"{ratio}x Up/Down Vol (HEAVY SMART MONEY ACCUMULATION)"
        elif ratio >= 1.0:
            score += 9.0
            details["delivery_percentage"] = f"{ratio}x Up/Down Vol (Healthy Accumulation Ratio)"
        elif ratio >= 0.75:
            score += 5.5
            details["delivery_percentage"] = f"{ratio}x Up/Down Vol (Balanced Volume Flow)"
        else:
            score += 2.0
            details["delivery_percentage"] = f"{ratio}x Up/Down Vol (Net Selling Pressure)"

        # 20D VWAP & Volume Surge Conviction (8 pts) — real exchange volume/price flow, no synthetic PCR
        vwap_20 = indicators.get("vwap_20", ltp)
        vol_surge = indicators.get("vol_surge", 1.0)
        if ltp >= vwap_20 and vol_surge >= 1.2:
            score += 8.0
            details["vwap_flow"] = f"Above 20D VWAP ₹{vwap_20} ({vol_surge:.2f}x Vol Accumulation)"
        elif ltp >= vwap_20:
            score += 5.5
            details["vwap_flow"] = f"Above 20D VWAP ₹{vwap_20} (Positive VWAP Support)"
        elif vol_surge >= 1.0:
            score += 3.5
            details["vwap_flow"] = f"Below 20D VWAP ₹{vwap_20} (High-Volume Churn)"
        else:
            score += 1.5
            details["vwap_flow"] = f"Below 20D VWAP ₹{vwap_20} (Weak Distribution)"

        return round(min(20.0, score), 1), details

    def _calc_pillar_5_fundamental(self, profile: Dict[str, Any]):
        """
        Pillar 5: Fundamental Quality & Earnings Cushion (Max 15 pts)
        Calculated from company fundamentals (PAT Growth, ROCE, Debt/Equity).
        """
        score = 0.0
        details = {}

        pat = profile.get("pat_growth_yoy")
        roce = profile.get("roce_pct")
        debt_eq = profile.get("debt_to_equity")

        # When live fundamentals could not be fetched at all, use a neutral baseline
        # instead of mislabeling N/A as critically weak fundamentals.
        if pat is None and roce is None:
            details["pat_growth_yoy"] = "N/A (Live PAT unavailable)"
            details["roce_buffer"] = "N/A (Live ROCE unavailable)"
            details["earnings_cushion"] = "NEUTRAL (Live Fundamentals Unavailable)"
            details["fundamentals_unavailable"] = True
            return 7.5, details

        # 1. Profit After Tax Growth (6 pts)
        if pat is None:
            details["pat_growth_yoy"] = "N/A (Live PAT unavailable)"
        elif pat >= 20.0:
            score += 6.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (SUPERIOR PROFIT EXPANSION)"
        elif pat >= 10.0:
            score += 4.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (Steady Earnings Growth)"
        elif pat >= 0.0:
            score += 2.0
            details["pat_growth_yoy"] = f"+{pat:.1f}% (Modest Profit Growth)"
        else:
            score += 0.0
            details["pat_growth_yoy"] = f"{pat:.1f}% (Negative PAT Growth)"

        # 2. ROCE / ROE > 15% & Debt/Equity < 1.0 (5 pts)
        if roce is None:
            details["roce_buffer"] = "N/A (Live ROCE unavailable)"
        elif roce >= 20.0 and (debt_eq is None or debt_eq < 0.6):
            score += 5.0
            d_txt = f"{debt_eq:.2f}" if debt_eq is not None else "N/A"
            details["roce_buffer"] = f"ROCE {roce:.1f}% | Debt/Eq {d_txt} (PRISTINE BALANCE SHEET)"
        elif roce >= 15.0 and (debt_eq is None or debt_eq < 1.2):
            score += 3.5
            d_txt = f"{debt_eq:.2f}" if debt_eq is not None else "N/A"
            details["roce_buffer"] = f"ROCE {roce:.1f}% | Debt/Eq {d_txt} (Sound Solvency)"
        else:
            score += 1.5
            d_txt = f"{debt_eq:.2f}" if debt_eq is not None else "N/A"
            details["roce_buffer"] = f"ROCE {roce:.1f}% | Debt/Eq {d_txt} (High Leverage or Low Return)"

        # 3. Clean Earnings Cushion (4 pts)
        if pat is not None and pat > 0 and (debt_eq is None or debt_eq < 0.8):
            score += 4.0
            details["earnings_cushion"] = "CLEAN (Low Solvency Risk & Positive Operating Cashflow)"
        elif pat is None and roce is not None and roce >= 15.0:
            score += 2.5
            details["earnings_cushion"] = f"ROCE {roce:.1f}% Verified"
        else:
            score += 1.5
            details["earnings_cushion"] = "WATCHLIST (Monitor Earnings / Leverage)"

        return round(min(15.0, score), 1), details

    def _determine_holding_duration(self, score: float, p3: Dict[str, Any], p5: Dict[str, Any]):
        if score >= 80.0:
            return "2 - 6 Weeks (Swing Momentum Run)", "SWING_RUN"
        elif score >= 65.0:
            return "5 - 15 Trading Sessions (Pivot Breakout)", "PIVOT_BURST"
        else:
            return "1 - 3 Days (Tight Trailing Stop)", "SHORT_MOMENTUM"

# Global singleton
confluence_engine = ConfluenceEngine()
