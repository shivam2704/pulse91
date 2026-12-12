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


class LLMQuantAnalyst:
    def __init__(self):
        self._explain_cache: Dict[str, Dict[str, Any]] = {}
        self._market_brief_cache: Optional[Dict[str, Any]] = None

    def _build_public_telemetry(self, evaluation: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sanitizes input to strictly public market & 5-pillar quant telemetry.
        Guarantees zero user/Demat/financial data ever enters an LLM prompt.
        """
        pillars = evaluation.get("pillars") or {}
        trade_plan = evaluation.get("trade_plan") or {}
        vcp = evaluation.get("minervini_vcp") or {}

        return {
            "symbol": evaluation.get("symbol"),
            "company_name": evaluation.get("company_name"),
            "sector": evaluation.get("sector"),
            "ltp": evaluation.get("ltp"),
            "confluence_score": evaluation.get("confluence_score"),
            "verdict": evaluation.get("verdict"),
            "horizon": evaluation.get("horizon_name"),
            "pillars": {
                "market_regime_score_out_of_20": (pillars.get("pillar_1_market_regime") or {}).get("score"),
                "sector_momentum_score_out_of_20": (pillars.get("pillar_2_sector_momentum") or {}).get("score"),
                "technical_structure_score_out_of_20": (pillars.get("pillar_3_technical_structure") or {}).get("score"),
                "institutional_footprint_score_out_of_20": (pillars.get("pillar_4_institutional_footprint") or {}).get("score"),
                "fundamental_health_score_out_of_20": (pillars.get("pillar_5_fundamental_health") or {}).get("score"),
            },
            "vcp_pivot": vcp.get("pivot_buy_point"),
            "entry_range": trade_plan.get("entry_range"),
            "stop_loss_price": trade_plan.get("stop_loss_price"),
            "stop_loss_pct": trade_plan.get("stop_loss_pct"),
            "target_1_price": trade_plan.get("target_1_price"),
            "target_1_pct": trade_plan.get("target_1_pct"),
        }

    def _build_prompt(self, telemetry: Dict[str, Any]) -> str:
        return (
            "You are an institutional Indian equity quant analyst for Pulse91. "
            "Analyze ONLY the public NSE stock telemetry below to answer whether a trader should consider buying or waiting based strictly on the 5-pillar confluence score and risk-reward.\n\n"
            f"Telemetry JSON:\n{json.dumps(telemetry, indent=2)}\n\n"
            "Respond ONLY with valid JSON (no markdown fences) containing these exact 4 keys:\n"
            '{\n'
            '  "action_verdict": "BUY SETUP" or "MOMENTUM WATCH" or "WAIT / AVOID",\n'
            '  "bullish_edge": "1 concise sentence citing specific score/VCP/target edge",\n'
            '  "key_risk": "1 concise sentence citing stop-loss risk, extension, or weak pillar",\n'
            '  "confluence_takeaway": "1 concise actionable sentence summarizing buy vs wait against the confluence score"\n'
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
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return self._parse_json_response(text)

    def _call_gemini(self, api_key: str, prompt: str) -> Optional[Dict[str, str]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 350},
        }
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(url, json=payload)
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
        weakest_val = 999
        for k, v in p.items():
            if v is not None and float(v) < weakest_val:
                weakest_val = float(v)
                weakest_name = k.replace("_score", "").replace("_", " ")

        if score >= 80:
            action = "BUY SETUP"
            takeaway = f"{sym} scores {score}/100 on the 5-pillar matrix, qualifying as a high-conviction setup near {t.get('entry_range', 'current levels')}."
        elif score >= 65:
            action = "MOMENTUM WATCH"
            takeaway = f"{sym} holds a moderate {score}/100 confluence score; wait for clean pivot confirmation before sizing up."
        else:
            action = "WAIT / AVOID"
            takeaway = f"{sym} scores {score}/100 (below the 65+ institutional threshold); patience is favored until structure improves."

        return {
            "action_verdict": action,
            "bullish_edge": f"Primary upside target is ₹{t1} (+{t1_pct}%) backed by {t.get('verdict', 'quant')} alignment across trend and institutional pillars.",
            "key_risk": f"Defined ATR stop-loss sits at ₹{sl} (-{sl_pct}%); {weakest_name} ({weakest_val}/20) is currently the softest pillar.",
            "confluence_takeaway": takeaway,
        }

    def explain_stock_setup(self, evaluation: Dict[str, Any], force_refresh: bool = False) -> Dict[str, Any]:
        """
        Generates a structured Buy-vs-Wait thesis strictly from public stock telemetry.
        """
        sym = str(evaluation.get("symbol") or "").upper()
        now = time.time()

        if not force_refresh and sym in self._explain_cache:
            cached = self._explain_cache[sym]
            if now - cached["timestamp"] < CACHE_TTL_SECONDS:
                return {**cached["data"], "cached": True}

        telemetry = self._build_public_telemetry(evaluation)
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

        payload = {
            "symbol": sym,
            **result,
            "provider": provider_used,
            "cached": False,
            "privacy_note": "Public quant telemetry only. Your Demat funds & orders are never shared with AI.",
        }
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
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
                body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 350}}
                with httpx.Client(timeout=8.0) as client:
                    resp = client.post(url, json=body)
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


llm_service = LLMQuantAnalyst()
