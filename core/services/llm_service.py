"""
pulse91/core/services/llm_service.py
Multi-Provider Free LLM Quant Analyst for Pulse91.
Cascade: Groq (Primary) -> OpenRouter (Backup) -> Gemini Flash (Backup) -> Deterministic Quant Fallback.

STRICT PRIVACY GUARANTEE:
Only public quantitative stock telemetry (5-pillar scores, VCP, ATR trade plan) is sent to LLMs.
User Demat balances, holdings, orders, and broker credentials are NEVER passed or accepted here.
"""

import os
import json
import time
import logging
from pathlib import Path
from typing import Dict, Any, Optional
import httpx
from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=ENV_FILE)

logger = logging.getLogger("pulse91.llm")

CACHE_TTL_SECONDS = 900  # 15-minute cache per stock symbol
IPO_ANALYSIS_TTL_SECONDS = 3600  # 1-hour cache per open IPO


class LLMQuantAnalyst:
    def __init__(self):
        self._explain_cache: Dict[str, Dict[str, Any]] = {}
        self._market_brief_cache: Optional[Dict[str, Any]] = None
        self._ipo_analysis_cache: Dict[str, Dict[str, Any]] = {}

    def _build_public_telemetry(self, evaluation: Dict[str, Any], news_sentiment: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Sanitizes input to strictly public market & 5-pillar quant telemetry.
        Guarantees zero user/Demat/financial data ever enters an LLM prompt.
        """
        pillars = evaluation.get("pillars") or {}
        trade_plan = evaluation.get("trade_plan") or {}
        vcp = evaluation.get("minervini_vcp") or {}

        telemetry = {
            "symbol": evaluation.get("symbol"),
            "company_name": evaluation.get("company_name"),
            "sector": evaluation.get("sector"),
            "ltp": evaluation.get("ltp"),
            "confluence_score": evaluation.get("confluence_score"),
            "verdict": evaluation.get("verdict"),
            "divergence_warning": evaluation.get("divergence_warning"),
            "horizon": evaluation.get("horizon_name"),
            "pillars": {
                "market_regime_score_out_of_15": (pillars.get("pillar_1_market_regime") or {}).get("score"),
                "relative_strength_score_out_of_15": (pillars.get("pillar_2_sector_momentum") or {}).get("score"),
                "technical_structure_score_out_of_25": (pillars.get("pillar_3_technical_structure") or {}).get("score"),
                "institutional_footprint_score_out_of_25": (pillars.get("pillar_4_institutional_footprint") or {}).get("score"),
                "fundamental_health_score_out_of_20": (pillars.get("pillar_5_fundamental_health") or {}).get("score"),
            },
            "gate_flags": evaluation.get("gate_flags") or [],
            "quality_metrics": evaluation.get("quality_metrics") or {},
            "vcp_pivot": vcp.get("pivot_buy_point"),
            "entry_range": trade_plan.get("entry_range"),
            "stop_loss_price": trade_plan.get("stop_loss_price"),
            "stop_loss_pct": trade_plan.get("stop_loss_pct"),
            "target_1_price": trade_plan.get("target_1_price"),
            "target_1_pct": trade_plan.get("target_1_pct"),
        }
        if news_sentiment:
            telemetry["news_sentiment"] = {
                "sentiment_label": news_sentiment.get("sentiment_label"),
                "headlines": news_sentiment.get("headlines") or [],
                "upcoming_high_risk_event": news_sentiment.get("upcoming_high_risk_event", False),
                "upcoming_events": news_sentiment.get("upcoming_events") or [],
            }
        return telemetry

    @staticmethod
    def _align_action_verdict(quant_verdict: Optional[str]) -> str:
        """Deterministic guardrail ensuring AI thesis badge never contradicts the quant verdict."""
        v = str(quant_verdict or "").upper()
        if "STRONG BUY" in v:
            return "BUY SETUP"
        if "MOMENTUM" in v:
            return "MOMENTUM WATCH"
        if "WATCHLIST" in v or "NEUTRAL" in v:
            return "WATCHLIST / WAIT"
        return "WAIT / AVOID"

    def _build_prompt(self, telemetry: Dict[str, Any]) -> str:
        aligned_verdict = self._align_action_verdict(telemetry.get("verdict"))
        return (
            "You are Pulse91's TradingAgents-style Multi-Specialist Equity Desk (Technical Analyst, Fundamental/News Analyst, "
            "Bull vs. Bear Researchers, and Risk Manager). Synthesize the public NSE stock telemetry and news sentiment below.\n"
            "The deterministic quant verdict is authoritative; you MUST set \"action_verdict\" to "
            f'"{aligned_verdict}" so the thesis stays aligned with the risk-gated quant engine, '
            "while candidly weighing the Bull case against the Bear case (weak pillars, wide stop-loss, divergence_warning, or negative news/event risk).\n\n"
            f"Telemetry JSON:\n{json.dumps(telemetry, indent=2)}\n\n"
            "Respond ONLY with valid JSON (no markdown fences) containing these exact 4 keys:\n"
            '{\n'
            f'  "action_verdict": "{aligned_verdict}",\n'
            '  "bullish_edge": "Bull Researcher: 1 concise sentence citing specific score/VCP/target or positive news edge",\n'
            '  "key_risk": "Bear Researcher: 1 concise sentence citing stop-loss risk, divergence, weak pillar, or news/event risk",\n'
            '  "confluence_takeaway": "Risk Manager: 1 concise actionable sentence reconciling Bull vs Bear aligned with the quant verdict"\n'
            '}'
        )

    def _parse_json_response(self, raw_text: str) -> Optional[Dict[str, str]]:
        if not raw_text:
            return None
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            parsed = json.loads(cleaned)
            if all(k in parsed for k in ("action_verdict", "bullish_edge", "key_risk", "confluence_takeaway")):
                return {
                    "action_verdict": str(parsed["action_verdict"])[:40],
                    "bullish_edge": str(parsed["bullish_edge"])[:280],
                    "key_risk": str(parsed["key_risk"])[:280],
                    "confluence_takeaway": str(parsed["confluence_takeaway"])[:320],
                }
        except Exception:
            pass
        return None

    def _call_openai_compatible(self, url: str, api_key: str, model: str, prompt: str, extra_headers: Optional[Dict[str, str]] = None) -> Optional[Dict[str, str]]:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            **(extra_headers or {})
        }
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 350,
        }
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return self._parse_json_response(text)

    def _call_gemini(self, api_key: str, prompt: str) -> Optional[Dict[str, str]]:
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 350},
        }
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return self._parse_json_response(text)

    def _deterministic_fallback(self, t: Dict[str, Any]) -> Dict[str, str]:
        score = float(t.get("confluence_score") or 0)
        sym = t.get("symbol", "STOCK")
        t1 = t.get("target_1_price")
        t1_pct = t.get("target_1_pct")
        sl = t.get("stop_loss_price")
        sl_pct = t.get("stop_loss_pct")
        p = t.get("pillars") or {}

        weakest_name = "risk-reward"
        weakest_val = 999.0
        weakest_max = 20
        for k, v in p.items():
            if v is not None:
                max_pts = (
                    25 if "out_of_25" in k
                    else (20 if "out_of_20" in k else (15 if "out_of_15" in k else 20))
                )
                if (float(v) / max_pts) < (weakest_val / weakest_max):
                    weakest_val = float(v)
                    weakest_max = max_pts
                    weakest_name = k.split("_score")[0].replace("_", " ")

        action = self._align_action_verdict(t.get("verdict"))
        if action == "BUY SETUP":
            takeaway = f"{sym} scores {score}/100 on the 5-pillar matrix with risk-gated alignment near {t.get('entry_range', 'current levels')}."
        elif action == "MOMENTUM WATCH":
            takeaway = f"{sym} holds a {score}/100 confluence score under momentum rules; wait for clean pivot confirmation and respect the {sl_pct}% stop-loss."
        else:
            takeaway = f"{sym} is gated to {t.get('verdict', 'WAIT / AVOID')} ({score}/100); patience is favored until fundamentals and risk-reward tighten."

        return {
            "action_verdict": action,
            "bullish_edge": f"Primary upside target is ₹{t1} (+{t1_pct}%) backed by {t.get('verdict', 'quant')} alignment across trend and institutional pillars.",
            "key_risk": f"Defined ATR stop-loss sits at ₹{sl} (-{sl_pct}%); {weakest_name} ({weakest_val}/{weakest_max}) is currently the softest pillar.",
            "confluence_takeaway": takeaway,
        }

    def explain_stock_setup(
        self,
        evaluation: Dict[str, Any],
        force_refresh: bool = False,
        news_sentiment: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Generates a structured Buy-vs-Wait thesis strictly from public stock telemetry & news sentiment.
        """
        sym = str(evaluation.get("symbol") or "").upper()
        now = time.time()

        if not force_refresh and sym in self._explain_cache:
            cached = self._explain_cache[sym]
            if now - cached["timestamp"] < CACHE_TTL_SECONDS:
                return {**cached["data"], "cached": True}

        telemetry = self._build_public_telemetry(evaluation, news_sentiment=news_sentiment)
        prompt = self._build_prompt(telemetry)

        result: Optional[Dict[str, str]] = None
        provider_used = "Quant Engine (Deterministic)"

        # 1. Primary: Groq (tries flagship models in order)
        groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
        if groq_key:
            for groq_model in ("qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                try:
                    result = self._call_openai_compatible(
                        "https://api.groq.com/openai/v1/chat/completions",
                        groq_key,
                        groq_model,
                        prompt,
                    )
                    if result:
                        provider_used = f"Groq ({groq_model})"
                        break
                except Exception as e:
                    logger.warning(f"Groq ({groq_model}) explain fallback triggered for {sym}: {e}")

        # 2. Backup: OpenRouter Free Tier
        openrouter_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
        if not result and openrouter_key:
            try:
                result = self._call_openai_compatible(
                    "https://openrouter.ai/api/v1/chat/completions",
                    openrouter_key,
                    "meta-llama/llama-3.3-70b-instruct:free",
                    prompt,
                    extra_headers={"HTTP-Referer": "https://pulse91.app", "X-Title": "Pulse91"},
                )
                if result:
                    provider_used = "OpenRouter (Llama 3.3 70B Free)"
            except Exception as e:
                logger.warning(f"OpenRouter explain fallback triggered for {sym}: {e}")

        # 3. Backup: Google Gemini Flash Free Tier
        gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if not result and gemini_key:
            try:
                result = self._call_gemini(gemini_key, prompt)
                if result:
                    provider_used = "Gemini 2.0 Flash"
            except Exception as e:
                logger.warning(f"Gemini explain fallback triggered for {sym}: {e}")

        # 4. Final Deterministic Quant Fallback (Zero Downtime)
        if not result:
            result = self._deterministic_fallback(telemetry)
            provider_used = "Quant Engine (Deterministic)"
        else:
            result["action_verdict"] = self._align_action_verdict(telemetry.get("verdict"))

        payload = {
            "symbol": sym,
            **result,
            "provider": provider_used,
            "cached": False,
            "privacy_note": "Public quant telemetry only. Your Demat funds & orders are never shared with AI.",
        }
        if len(self._explain_cache) >= 200:
            oldest_key = min(self._explain_cache, key=lambda k: self._explain_cache[k]["timestamp"])
            self._explain_cache.pop(oldest_key, None)
        self._explain_cache[sym] = {"data": payload, "timestamp": now}
        return payload

    def _run_llm_cascade(self, prompt: str, required_keys: tuple) -> tuple[Optional[Dict[str, str]], str]:
        """Runs Groq -> OpenRouter -> Gemini cascade and parses JSON with required_keys."""
        def _parse_generic(raw_text: str) -> Optional[Dict[str, str]]:
            if not raw_text:
                return None
            cleaned = raw_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.strip("`")
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:].strip()
            try:
                parsed = json.loads(cleaned)
                if all(k in parsed for k in required_keys):
                    return {k: str(parsed[k])[:320] for k in required_keys}
            except Exception:
                pass
            return None

        groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
        if groq_key:
            for groq_model in ("qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"):
                try:
                    headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
                    body = {"model": groq_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 350}
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=body)
                        resp.raise_for_status()
                        parsed = _parse_generic(resp.json()["choices"][0]["message"]["content"])
                        if parsed:
                            return parsed, f"Groq ({groq_model})"
                except Exception as e:
                    logger.warning(f"Groq ({groq_model}) brief fallback: {e}")

        openrouter_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
        if openrouter_key:
            try:
                headers = {
                    "Authorization": f"Bearer {openrouter_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://pulse91.app",
                    "X-Title": "Pulse91",
                }
                body = {"model": "meta-llama/llama-3.3-70b-instruct:free", "messages": [{"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 350}
                with httpx.Client(timeout=8.0) as client:
                    resp = client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=body)
                    resp.raise_for_status()
                    parsed = _parse_generic(resp.json()["choices"][0]["message"]["content"])
                    if parsed:
                        return parsed, "OpenRouter (Llama 3.3 70B Free)"
            except Exception as e:
                logger.warning(f"OpenRouter brief fallback: {e}")

        gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if gemini_key:
            try:
                url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
                body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 350}}
                with httpx.Client(timeout=5.0) as client:
                    resp = client.post(url, headers={"x-goog-api-key": gemini_key}, json=body)
                    resp.raise_for_status()
                    parsed = _parse_generic(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
                    if parsed:
                        return parsed, "Gemini 2.0 Flash"
            except Exception as e:
                logger.warning(f"Gemini brief fallback: {e}")

        return None, "Quant Engine (Deterministic)"

    def generate_market_brief(self, regime: Dict[str, Any], top_sectors: list, top_picks: list, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Generates a 60-second institutional Dalal Street market brief using ONLY public macro & sector data.
        Cached for 60 minutes per trading session.
        """
        now = time.time()
        if not force_refresh and self._market_brief_cache:
            if now - self._market_brief_cache["timestamp"] < 3600:
                return {**self._market_brief_cache["data"], "cached": True}

        macro = {
            "nifty_50": regime.get("nifty_ltp"),
            "nifty_change_pct": regime.get("nifty_change_pct"),
            "regime_status": regime.get("regime_status"),
            "adx_14": regime.get("adx_14"),
            "fii_net_cr": regime.get("fii_cr"),
            "dii_net_cr": regime.get("dii_cr"),
            "net_institutional_flow_cr": regime.get("fii_dii_net_flow_cr"),
            "leading_sectors": top_sectors[:3],
            "top_quant_leaders": [p.get("symbol") for p in top_picks[:5] if isinstance(p, dict)],
        }

        prompt = (
            "You are the Chief Market Strategist for Pulse91 (Dalal Street Quant Terminal). "
            "Synthesize the public NSE macro & institutional flow telemetry below into a crisp morning/live desk brief.\n\n"
            f"Macro Telemetry:\n{json.dumps(macro, indent=2)}\n\n"
            "Respond ONLY with valid JSON (no markdown fences) with these exact 4 keys:\n"
            '{\n'
            '  "regime_badge": "BULLISH" or "CAUTIOUS" or "DEFENSIVE",\n'
            '  "market_tone": "1 concise sentence on NIFTY trend & ADX strength",\n'
            '  "flow_takeaway": "1 concise sentence on FII vs DII institutional net flows",\n'
            '  "focus_sectors": "1 concise sentence highlighting leading sectors & top quant leaders"\n'
            '}'
        )

        keys = ("regime_badge", "market_tone", "flow_takeaway", "focus_sectors")
        parsed, provider = self._run_llm_cascade(prompt, keys)

        if not parsed:
            reg_str = str(macro.get("regime_status") or "NEUTRAL").upper()
            badge = "BULLISH" if "BULL" in reg_str else ("DEFENSIVE" if "BEAR" in reg_str else "CAUTIOUS")
            net_flow = macro.get("net_institutional_flow_cr") or 0
            parsed = {
                "regime_badge": badge,
                "market_tone": f"NIFTY 50 trades at {macro.get('nifty_50')} ({macro.get('nifty_change_pct')}%) in a {reg_str.replace('_', ' ').title()} regime (ADX {macro.get('adx_14')}).",
                "flow_takeaway": f"Combined FII/DII net institutional cash flow stands at ₹{net_flow:+,} Cr.",
                "focus_sectors": f"Quant leadership is concentrated in {', '.join(macro['leading_sectors']) or 'key Nifty sectors'} led by {', '.join(macro['top_quant_leaders'][:3]) or 'top setups'}.",
            }

        payload = {
            **parsed,
            "provider": provider,
            "cached": False,
        }
        self._market_brief_cache = {"data": payload, "timestamp": now}
        return payload

    def _run_gemini_grounded_ipo(self, prompt: str, required_keys: tuple):
        """
        Uses Gemini 2.0 Flash with Google Search Grounding to fetch verified public
        RHP/DRHP company financials (Revenue, PAT, P/E, RoNW) without hallucination.
        """
        gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if not gemini_key:
            return None, [], None
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "tools": [{"google_search": {}}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 500},
            }
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(url, headers={"x-goog-api-key": gemini_key}, json=body)
                resp.raise_for_status()
                data = resp.json()

            cand = (data.get("candidates") or [{}])[0]
            raw_text = ((cand.get("content") or {}).get("parts") or [{}])[0].get("text", "")
            cleaned = raw_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.strip("`")
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:].strip()
            # Extract JSON object if wrapped in prose
            start_idx = cleaned.find("{")
            end_idx = cleaned.rfind("}")
            if start_idx != -1 and end_idx > start_idx:
                cleaned = cleaned[start_idx : end_idx + 1]

            parsed = json.loads(cleaned)
            if not all(k in parsed for k in required_keys):
                return None, [], None
            sanitized = {k: str(parsed[k])[:360] for k in required_keys}

            sources = []
            seen_urls = set()
            chunks = ((cand.get("groundingMetadata") or {}).get("groundingChunks") or [])
            for ch in chunks:
                web = ch.get("web") or {}
                u = (web.get("uri") or "").strip()
                t = (web.get("title") or "").strip()
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    sources.append({"title": t[:60] or "Source", "url": u})
                    if len(sources) >= 3:
                        break
            return sanitized, sources, "Gemini 2.0 Flash (Search Grounded)"
        except Exception as e:
            logger.warning(f"Gemini grounded IPO fallback: {e}")
            return None, [], None

    def analyze_open_ipo(self, ipo: Dict[str, Any], force_refresh: bool = False) -> Dict[str, Any]:
        """
        Generates an institutional-grade analysis for a currently OPEN NSE IPO
        combining NSE /api/ipo-detail QIB/NII/Retail book with Search-Grounded RHP financials.
        Cached for 1 hour per IPO key (bounded to 100 entries).
        """
        cache_key = (ipo.get("symbol") or ipo.get("company_name") or "UNKNOWN").upper()
        now = time.time()
        cached_entry = self._ipo_analysis_cache.get(cache_key)
        if not force_refresh and cached_entry and (now - cached_entry["timestamp"]) < IPO_ANALYSIS_TTL_SECONDS:
            return {**cached_entry["data"], "cached": True}

        telemetry = {
            "company_name": ipo.get("company_name"),
            "symbol": ipo.get("symbol"),
            "board": ipo.get("board"),
            "price_band": ipo.get("price_band"),
            "offer_dates": f"{ipo.get('start_date', '')} to {ipo.get('end_date', '')}".strip(),
            "issue_type": ipo.get("issue_type"),
            "lot_size": ipo.get("lot_size"),
            "issue_size_detail": ipo.get("issue_size_detail"),
            "total_subscription_x": ipo.get("subscription_x"),
            "qib_subscription_x": ipo.get("qib_x"),
            "nii_subscription_x": ipo.get("nii_x"),
            "retail_subscription_x": ipo.get("retail_x"),
            "fii_shares_bid": ipo.get("fii_bids"),
            "dii_shares_bid": ipo.get("dii_bids"),
            "mutual_fund_shares_bid": ipo.get("mf_bids"),
            "demand_verdict": ipo.get("demand_verdict"),
        }

        keys = ("verdict", "financials_summary", "demand_signal", "key_risk", "takeaway")
        grounded_prompt = (
            f"You are an Indian primary-market (IPO) institutional analyst for Pulse91. "
            f"Use Google Search to look up the verified RHP/DRHP financials and valuation for the Indian IPO '{ipo.get('company_name')}' "
            f"(Symbol: {ipo.get('symbol') or 'N/A'}, Price Band: {ipo.get('price_band')}), and combine them with the live NSE book telemetry below.\n"
            "STRICT RULE: Only cite Revenue, PAT/Profit, P/E, RoNW, Debt, or Issue Size (₹ Cr) that you directly verify from search results or the telemetry below. "
            "If a financial metric is not verified, state 'Not reported in verified filings' — NEVER guess.\n\n"
            f"Live NSE Book Telemetry:\n{json.dumps(telemetry, indent=2)}\n\n"
            "Respond ONLY with valid JSON (no markdown fences) with these exact 5 keys:\n"
            '{\n'
            '  "verdict": "STRONG BUY / APPLY" or "APPLY (LISTING / SELECTIVE)" or "WAIT / AVOID",\n'
            '  "financials_summary": "1-2 concise sentences summarizing verified Revenue/PAT growth, P/E valuation at upper band, and Fresh vs OFS split",\n'
            '  "demand_signal": "1 concise sentence interpreting live NSE QIB/NII/Retail and FII/MF participation",\n'
            '  "key_risk": "1 concise sentence citing valuation, OFS overhang, debt/margin risk, or SME liquidity",\n'
            '  "takeaway": "1 concise actionable sentence for retail/HNI applicants"\n'
            '}'
        )

        parsed, sources, provider = self._run_gemini_grounded_ipo(grounded_prompt, keys)

        if not parsed:
            sources = []
            no_guess_prompt = (
                "You are an Indian primary-market (IPO) institutional analyst for Pulse91. "
                "Analyze ONLY the live NSE open IPO book telemetry below. Do NOT invent Revenue, PAT, P/E, or GMP numbers not present in the telemetry.\n\n"
                f"Open IPO Telemetry:\n{json.dumps(telemetry, indent=2)}\n\n"
                "Respond ONLY with valid JSON (no markdown fences) with these exact 4 keys:\n"
                '{\n'
                '  "verdict": "STRONG DEMAND" or "MODERATE / SELECTIVE" or "WAIT / AVOID",\n'
                '  "demand_signal": "1 concise sentence interpreting live subscription (total/QIB/FII/MF/NII/retail) and board type",\n'
                '  "key_risk": "1 concise sentence citing liquidity/SME risk, OFS overhang, or post-listing volatility",\n'
                '  "takeaway": "1 concise actionable sentence for retail/HNI applicants before the issue closes"\n'
                '}'
            )
            cascade_keys = ("verdict", "demand_signal", "key_risk", "takeaway")
            parsed, provider = self._run_llm_cascade(no_guess_prompt, cascade_keys)

        if not parsed:
            sub = ipo.get("subscription_x")
            qib = ipo.get("qib_x")
            board = ipo.get("board") or "Mainboard"
            band = ipo.get("price_band") or "TBA"
            if (qib is not None and qib >= 5.0) or (sub is not None and sub >= 5.0):
                verdict = "STRONG DEMAND"
            elif sub is not None and sub >= 1.5:
                verdict = "MODERATE / SELECTIVE"
            else:
                verdict = "WAIT / AVOID"

            sub_text = f"{sub}x overall" if sub is not None else "early/live"
            qib_text = f" with QIB at {qib}x" if qib is not None else ""
            parsed = {
                "verdict": verdict,
                "demand_signal": f"{ipo.get('company_name')} ({board}, {band}) shows {sub_text} subscription{qib_text}.",
                "key_risk": (
                    "SME issues carry higher post-listing illiquidity and wider circuit swings."
                    if board == "SME"
                    else "Watch final-day QIB institutional participation and OFS component before committing capital."
                ),
                "takeaway": (
                    "Strong institutional/overall traction; review RHP valuation before applying."
                    if (qib is not None and qib >= 5.0) or (sub is not None and sub >= 3.0)
                    else "Track institutional QIB build-up closer to issue close before deciding."
                ),
            }

        payload = {
            **parsed,
            "sources": sources,
            "provider": provider,
            "cached": False,
        }
        if len(self._ipo_analysis_cache) >= 100:
            oldest_key = min(self._ipo_analysis_cache, key=lambda k: self._ipo_analysis_cache[k]["timestamp"])
            self._ipo_analysis_cache.pop(oldest_key, None)
        self._ipo_analysis_cache[cache_key] = {"data": payload, "timestamp": now}
        return payload


llm_service = LLMQuantAnalyst()
