import React, { useState, useEffect } from 'react';
import { CheckCircle2, AlertTriangle, ShieldCheck, Target, ArrowRight, TrendingUp, Layers, Percent, BarChart3, X, ChevronLeft, ChevronRight, Sparkles, RefreshCw, Lock, ShoppingCart, Briefcase, Star } from 'lucide-react';
import StockCandleChart from './StockCandleChart';
import StockOrderBookPanel from './StockOrderBookPanel';
import { api } from '../services/api';
import { formatINR, formatBuyZone, formatHorizon } from '../utils/formatters';
import InfoTooltip from './InfoTooltip';

export default function StockConfluenceCard({
  stockData,
  dematMode,
  brokerName,
  holding,
  onExitPosition,
  onExecuteOrder,
  onOpenWhatsApp,
  onClose,
  onPrev,
  onNext,
  hasPrev,
  hasNext,
  isWatchlisted = false,
  onToggleWatchlist = null
}) {
  if (!stockData) return null;

  const { symbol, company_name, sector, ltp, confluence_score, verdict, horizon_name, conviction_rate, trade_plan, pillars, minervini_vcp, trend_template, canslim, stockbee } = stockData;
  const isStrong = verdict === 'STRONG BUY';

  const [aiThesis, setAiThesis] = useState(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState(null);
  const [showOrderBook, setShowOrderBook] = useState(false); // Collapsed by default
  const [shareholding, setShareholding] = useState(null);
  const [corporateEvents, setCorporateEvents] = useState([]);

  const fetchAiThesis = async (refresh = false, isCancelled = () => false) => {
    if (!symbol) return;
    setAiLoading(true);
    setAiError(null);
    try {
      const res = await api.scan.explainStock(symbol, refresh);
      if (!isCancelled()) setAiThesis(res);
    } catch (err) {
      if (!isCancelled()) setAiError(err?.message || 'Failed to generate AI quant thesis.');
    } finally {
      if (!isCancelled()) setAiLoading(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    setAiThesis(null);
    fetchAiThesis(false, () => cancelled);
    setShareholding(null);
    setCorporateEvents([]);
    if (symbol) {
      api.scan.getShareholding(symbol)
        .then((res) => {
          if (!cancelled && res?.available) setShareholding(res);
        })
        .catch(() => {});
      api.scan.getCorporateEvents(symbol)
        .then((res) => {
          if (!cancelled && Array.isArray(res?.events)) setCorporateEvents(res.events);
        })
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [symbol]);

  return (
    <div className="bg-[#0c101a] border border-[#1d263a] rounded-xl p-3 sm:p-5 mb-6 shadow-2xl">
      {/* Top Banner with Navigation & Close */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 sm:gap-4 pb-3.5 sm:pb-4 border-b border-[#1b2336]">
        <div className="flex items-start sm:items-center gap-2.5 sm:gap-3 w-full sm:w-auto min-w-0">
          {(onPrev || onNext) && (hasPrev || hasNext) && (
            <div className="flex items-center bg-[#141a29] border border-[#20283d] rounded-lg p-0.5 shrink-0">
              <button
                onClick={onPrev}
                disabled={!hasPrev}
                className="p-1 rounded text-gray-400 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed"
                title="Previous Stock"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                onClick={onNext}
                disabled={!hasNext}
                className="p-1 rounded text-gray-400 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed"
                title="Next Stock"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          )}

          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap">
              <span className="font-mono font-bold text-lg sm:text-xl text-white">{symbol}</span>
              <span className="text-xs sm:text-sm text-gray-400 font-medium truncate max-w-[180px] sm:max-w-none">— {company_name}</span>
              <span className="text-[11px] sm:text-xs bg-[#161d2d] text-gray-400 border border-[#222b40] px-2 py-0.5 rounded">
                {sector}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 mt-1 text-xs text-gray-400">
              <span>LTP: <strong className="font-mono text-white text-sm">{formatINR(ltp)}</strong></span>
              <span>•</span>
              <span>Horizon: <strong className="text-gray-200">{formatHorizon(horizon_name)}</strong></span>
            </div>
          </div>

          {onClose && (
            <button
              onClick={onClose}
              className="sm:hidden p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#222d42] text-gray-400 hover:text-white transition-colors cursor-pointer shrink-0"
              title="Close Deep-Dive"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Score & Verdict Header & Close */}
        <div className="flex flex-wrap items-center justify-between sm:justify-end gap-3 sm:gap-4 shrink-0 w-full sm:w-auto pt-2.5 sm:pt-0 border-t sm:border-t-0 border-[#161d2d]">
          <div className="text-left sm:text-right pr-3 sm:pr-4 border-r border-[#1b2336]">
            <div className="text-[10px] text-gray-400 uppercase tracking-wider font-semibold flex items-center sm:justify-end gap-1">
              <span>5-Pillar Score</span>
              <InfoTooltip text="Combines Market Regime, Relative Strength vs Nifty, Moving Averages/RSI/Volume, Accumulation Flow, and Fundamentals." align="right" side="bottom" />
            </div>
            <div className="flex items-baseline gap-1 sm:justify-end font-mono mt-0.5">
              <span className="text-xl sm:text-2xl font-bold text-white leading-none">{confluence_score}</span>
              <span className="text-xs text-gray-500">/100</span>
            </div>
            <span className="text-[10px] text-emerald-400 font-medium block mt-0.5 whitespace-nowrap">{conviction_rate}</span>
          </div>

          <div className="flex flex-col items-end gap-1.5">
            <span className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider whitespace-nowrap ${
              isStrong
                ? 'badge-strong-buy'
                : verdict?.includes('MOMENTUM')
                ? 'badge-momentum-buy'
                : verdict?.includes('AVOID')
                ? 'badge-avoid'
                : 'badge-neutral'
            }`}>
              {verdict}
            </span>
            <div className="flex items-center gap-1.5 sm:gap-2">
              {onToggleWatchlist && (
                <button
                  type="button"
                  onClick={() => onToggleWatchlist(symbol)}
                  title={isWatchlisted ? 'Remove from Watchlist & Alerts' : 'Star to Watchlist (Pivot & Score Alerts)'}
                  className={`p-2 rounded-lg border transition-colors cursor-pointer ${
                    isWatchlisted
                      ? 'bg-amber-500/15 border-amber-500/40 text-amber-400'
                      : 'bg-[#161d2d] border-[#222d42] text-gray-400 hover:text-amber-300'
                  }`}
                >
                  <Star className={`w-3.5 h-3.5 ${isWatchlisted ? 'fill-amber-400 text-amber-400' : ''}`} />
                </button>
              )}
              <button
                onClick={() => onExecuteOrder(stockData)}
                className="inline-flex items-center justify-center gap-1.5 px-3 sm:px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs transition-colors shadow-sm whitespace-nowrap cursor-pointer"
              >
                <ShoppingCart className="w-3.5 h-3.5" />
                <span>{dematMode === 'SANDBOX' ? 'Paper Buy' : 'Buy'}</span>
              </button>
            </div>
          </div>

          {onClose && (
            <button
              onClick={onClose}
              className="hidden sm:block p-2 rounded-lg bg-[#161d2d] hover:bg-[#222d42] text-gray-400 hover:text-white transition-colors cursor-pointer self-center"
              title="Close Deep-Dive"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Trade Execution Plan Card */}
      <div className="bg-[#111726] border border-[#1e283d] rounded-lg p-3.5 mt-4 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
        <div>
          <span className="text-gray-400 block text-[11px]">Recommended Buy Zone</span>
          <span className="font-mono font-bold text-white text-xs">{formatBuyZone(trade_plan?.entry_range, ltp)}</span>
        </div>
        <div>
          <span className="text-gray-400 block text-[11px]">Stop-Loss Level</span>
          <span className="font-mono font-bold text-red-400 text-xs">
            {formatINR(trade_plan?.stop_loss_price)} (-{Number(trade_plan?.stop_loss_pct || 0).toFixed(2)}%)
          </span>
        </div>
        <div>
          <span className="text-gray-400 block text-[11px]">Target 1 (1:2 R:R)</span>
          <span className="font-mono font-bold text-emerald-400 text-xs">
            {formatINR(trade_plan?.target_1_price)} (+{Number(trade_plan?.target_1_pct || 0).toFixed(2)}%)
          </span>
        </div>
        <div>
          <span className="text-gray-400 block text-[11px]">Target 2 (1:3.2 R:R)</span>
          <span className="font-mono font-bold text-emerald-400 text-xs">
            {formatINR(trade_plan?.target_2_price)} (+{Number(trade_plan?.target_2_pct || 0).toFixed(2)}%)
          </span>
        </div>
      </div>

      {/* Why This Score? Deterministic Transparent Breakdown */}
      {(stockData?.score_explanation?.summary || stockData?.quality_metrics) && (() => {
        const exp = stockData.score_explanation;
        const qm = stockData.quality_metrics || {};
        const rsRank = trend_template?.rs_rank;
        const rsSrc = trend_template?.rs_rank_source === 'CROSS_SECTIONAL' ? 'Index %ile' : 'Est.';
        return (
          <div className="mt-3 bg-[#0f1422] border border-[#1d273d] rounded-lg p-3.5 text-xs">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-[#1b2336]">
              <div className="flex items-center gap-2 flex-wrap">
                <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
                <span className="font-bold text-white">Why {confluence_score}/100?</span>
                {exp?.summary && (
                  <span className="text-[11px] text-gray-300">{exp.summary}</span>
                )}
              </div>
              <div className="flex items-center gap-1.5 flex-wrap font-mono text-[10px]">
                {qm.adtv_20_cr != null && (
                  <span className="px-2 py-0.5 rounded bg-[#141c2e] border border-[#222f4a] text-gray-300">
                    ADTV ₹{Number(qm.adtv_20_cr).toFixed(1)}Cr/d
                  </span>
                )}
                {qm.atr_pct != null && (
                  <span className="px-2 py-0.5 rounded bg-[#141c2e] border border-[#222f4a] text-gray-300">
                    ATR {Number(qm.atr_pct).toFixed(2)}%
                  </span>
                )}
                {qm.delivery_pct != null && (
                  <span className="px-2 py-0.5 rounded bg-[#141c2e] border border-[#222f4a] text-gray-300">
                    Deliv {Number(qm.delivery_pct).toFixed(1)}%
                  </span>
                )}
                {qm.fii_dii_pct != null && (
                  <span className="px-2 py-0.5 rounded bg-[#141c2e] border border-[#222f4a] text-gray-300">
                    FII+DII {Number(qm.fii_dii_pct).toFixed(1)}%
                  </span>
                )}
                {rsRank != null && rsRank > 0 && (
                  <span className="px-2 py-0.5 rounded bg-[#141c2e] border border-[#222f4a] text-cyan-300" title={`Relative Strength Rank (${rsSrc})`}>
                    RS {rsRank}/99
                  </span>
                )}
              </div>
            </div>

            {(exp?.strengths?.length > 0 || exp?.drags?.length > 0) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2.5 text-[11px]">
                <div className="bg-[#0b101b] border border-emerald-500/20 rounded-md p-2.5">
                  <span className="text-emerald-400 font-semibold block mb-1">What&apos;s Helping Score</span>
                  {exp?.strengths?.length > 0 ? (
                    <ul className="space-y-1 text-gray-300">
                      {exp.strengths.map((item, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <span className="text-gray-500">No major positive drivers yet.</span>
                  )}
                </div>

                <div className="bg-[#0b101b] border border-amber-500/20 rounded-md p-2.5">
                  <span className="text-amber-400 font-semibold block mb-1">What&apos;s Holding It Back</span>
                  {exp?.drags?.length > 0 ? (
                    <ul className="space-y-1 text-gray-300">
                      {exp.drags.map((item, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <span className="text-emerald-400/80">No major drags detected.</span>
                  )}
                </div>
              </div>
            )}
          </div>
        );
      })()}

      {/* Risk / Quality Gate Warnings (explains why a stock was capped or flagged) */}
      {Array.isArray(stockData?.gate_flags) && stockData.gate_flags.length > 0 && (
        <div className="mt-3 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3.5 py-2.5 flex items-start gap-2.5 text-xs">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <div className="font-semibold text-rose-300">
              Quality / Risk Gates Applied
              {stockData.score_cap != null && stockData.raw_confluence_score > confluence_score && (
                <span className="ml-2 font-mono text-[10px] text-rose-200/80">
                  (Raw {stockData.raw_confluence_score} → Capped at {confluence_score})
                </span>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {stockData.gate_flags.map((flag, idx) => (
                <span key={idx} className="font-mono text-[10px] bg-[#0d121c] border border-rose-500/25 px-2 py-0.5 rounded text-rose-200">
                  {flag}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Upcoming NSE Corporate Events / Earnings Risk Guard */}
      {corporateEvents.length > 0 && (
        <div className="mt-3 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3.5 py-2.5 flex items-center gap-2.5 flex-wrap text-xs">
          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
          <span className="font-semibold text-amber-300">Upcoming NSE Event:</span>
          <div className="flex items-center gap-2 flex-wrap">
            {corporateEvents.slice(0, 3).map((ev, idx) => (
              <span key={idx} className="font-mono text-[11px] bg-[#0d121c] border border-amber-500/25 px-2 py-0.5 rounded text-gray-200">
                {ev.title} • {ev.date} ({ev.days_away === 0 ? 'Today' : `in ${ev.days_away}d`})
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Stock-Specific User Holding Bar (Shown only if user holds this stock) */}
      {holding && (() => {
        const qty = Number(holding.quantity || 0);
        const avgBuy = Number(holding.avg_buy_price ?? holding.entry_price ?? 0);
        const curPrice = Number(ltp || avgBuy);
        const pnl = holding.unrealized_pnl != null ? Number(holding.unrealized_pnl) : (curPrice - avgBuy) * qty;
        const pnlPct = holding.pnl_pct != null ? Number(holding.pnl_pct) : (avgBuy > 0 ? ((curPrice - avgBuy) / avgBuy) * 100 : 0);
        const isPos = pnl >= 0;
        return (
          <div className="bg-blue-500/10 border border-blue-500/25 rounded-lg px-3.5 py-2.5 mt-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-3 flex-wrap">
              <span className="inline-flex items-center gap-1.5 text-blue-300 font-bold">
                <Briefcase className="w-3.5 h-3.5 text-blue-400" />
                <span>Your {dematMode === 'LIVE_DEMAT' ? 'Demat' : 'Sandbox'} Holding:</span>
              </span>
              <span className="font-mono text-white font-bold">{qty} Shares</span>
              <span className="text-gray-500">•</span>
              <span className="font-mono text-gray-300">Avg {formatINR(avgBuy)}</span>
              <span className="text-gray-500">•</span>
              <span className={`font-mono font-bold ${isPos ? 'text-emerald-400' : 'text-red-400'}`}>
                P&amp;L: {isPos ? '+' : '-'}{formatINR(Math.abs(pnl))} ({isPos ? '+' : ''}{pnlPct.toFixed(2)}%)
              </span>
            </div>
            {onExitPosition && (
              <button
                type="button"
                onClick={() => onExitPosition(symbol)}
                className="px-3 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 font-semibold text-[11px] transition-colors self-start sm:self-auto cursor-pointer"
              >
                Sell / Exit
              </button>
            )}
          </div>
        );
      })()}

      {/* AI Quant Thesis: Buy vs Wait against Confluence Score */}
      <div className="bg-[#0f1524] border border-[#1e273d] rounded-lg p-3.5 mt-3 text-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2.5 border-b border-[#1b2438]">
          <div className="flex items-center gap-2 flex-wrap">
            <Sparkles className="w-4 h-4 text-blue-400 shrink-0" />
            <span className="font-bold text-white">AI Quant Thesis — Buy vs Wait</span>
            {aiThesis?.action_verdict && (
              <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase ${
                aiThesis.action_verdict.includes('BUY')
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                  : aiThesis.action_verdict.includes('WATCH')
                  ? 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                  : 'bg-red-500/15 text-red-400 border border-red-500/30'
              }`}>
                {aiThesis.action_verdict}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[10px] font-mono text-gray-400 bg-[#141b2c] border border-[#222c42] px-2 py-0.5 rounded" title="Your Demat cash, holdings, and orders are never shared with AI">
              <Lock className="w-2.5 h-2.5 text-blue-400" />
              Public Telemetry Only
            </span>
            <button
              type="button"
              onClick={() => fetchAiThesis(true)}
              disabled={aiLoading}
              className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono bg-[#151e30] hover:bg-[#1b273d] text-gray-300 border border-[#23304a] transition-colors cursor-pointer disabled:opacity-50"
              title="Regenerate AI Quant Thesis"
            >
              <RefreshCw className={`w-3 h-3 ${aiLoading ? 'animate-spin text-emerald-400' : ''}`} />
              <span>{aiLoading ? 'Analyzing...' : 'Refresh'}</span>
            </button>
          </div>
        </div>

        {aiLoading && !aiThesis ? (
          <div className="py-3 flex items-center gap-2 text-gray-400 font-mono text-[11px]">
            <RefreshCw className="w-3.5 h-3.5 animate-spin text-emerald-400" />
            <span>Evaluating {symbol} against 5-pillar confluence score...</span>
          </div>
        ) : aiError ? (
          <div className="pt-2 text-red-400 font-mono text-[11px]">{aiError}</div>
        ) : aiThesis ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2.5 text-[11px] leading-relaxed">
            <div className="bg-[#0b101b] border border-[#192236] rounded-md p-2.5">
              <span className="text-emerald-400 font-semibold block mb-0.5">Bullish Edge</span>
              <p className="text-gray-300">{aiThesis.bullish_edge}</p>
            </div>
            <div className="bg-[#0b101b] border border-[#192236] rounded-md p-2.5">
              <span className="text-red-400 font-semibold block mb-0.5">Key Risk</span>
              <p className="text-gray-300">{aiThesis.key_risk}</p>
            </div>
            <div className="bg-[#0b101b] border border-[#192236] rounded-md p-2.5">
              <span className="text-cyan-400 font-semibold block mb-0.5">Confluence Verdict</span>
              <p className="text-gray-200">{aiThesis.confluence_takeaway}</p>
            </div>
          </div>
        ) : null}

        {aiThesis && (
          <div className="mt-2 pt-1.5 border-t border-[#182134] flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-gray-500">
            <span>Engine: {aiThesis.provider} {aiThesis.cached ? '• Cached (15m)' : ''}</span>
            <span>Analytical summary only — not SEBI investment advice. User Demat funds never shared.</span>
          </div>
        )}
      </div>

      {/* TradingView Lightweight Candlestick Chart + Collapsible Orders & Depth Side Panel */}
      <div className={showOrderBook ? 'grid grid-cols-1 lg:grid-cols-3 gap-3 items-start' : 'w-full'}>
        <div className={showOrderBook ? 'lg:col-span-2' : 'w-full'}>
          <StockCandleChart
            symbol={symbol}
            ltp={ltp}
            tradePlan={{
              target_1: trade_plan?.target_1_price,
              target_2: trade_plan?.target_2_price,
              stop_loss_price: trade_plan?.stop_loss_price
            }}
            vcpData={minervini_vcp}
            showOrderBook={showOrderBook}
            onToggleOrderBook={() => setShowOrderBook((prev) => !prev)}
          />
        </div>
        {showOrderBook && (
          <div className="lg:col-span-1">
            <StockOrderBookPanel
              symbol={symbol}
              ltp={ltp}
              dematMode={dematMode}
              brokerName={brokerName}
              onExecuteOrder={() => onExecuteOrder && onExecuteOrder(stockData)}
            />
          </div>
        )}
      </div>

      {/* Shareholding Pattern (Promoters, FIIs, DIIs, Public) */}
      {shareholding?.breakdown?.length > 0 && (
        <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3.5 mt-4 text-xs">
          <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#1b2336] mb-3 flex-wrap">
            <div className="flex items-center gap-2">
              <span className="font-bold text-white">Shareholding Pattern</span>
              <InfoTooltip text="Quarterly ownership breakdown across Promoters, Foreign Institutional Investors (FIIs), Domestic Institutions (DIIs), and Public/Retail." />
              {shareholding.quarter && (
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#161d2d] text-gray-400 border border-[#222b40]">
                  {shareholding.quarter}
                </span>
              )}
            </div>
            {shareholding.shareholders && (
              <span className="text-[11px] font-mono text-gray-400">
                Shareholders: <strong className="text-gray-200">{shareholding.shareholders}</strong>
              </span>
            )}
          </div>

          {/* Stacked Bar */}
          <div className="w-full h-2.5 rounded-full overflow-hidden flex bg-[#161d2d] mb-3">
            {shareholding.breakdown.map((item) => (
              <div
                key={item.label}
                style={{ width: `${Math.max(0, item.pct)}%`, backgroundColor: item.color }}
                title={`${item.label}: ${item.pct}%`}
              />
            ))}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {shareholding.breakdown.map((item) => (
              <div key={item.label} className="bg-[#131929] border border-[#1e273d] rounded-lg px-3 py-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: item.color }} />
                  <span className="text-[11px] text-gray-300 truncate">{item.label}</span>
                </div>
                <div className="text-right font-mono shrink-0">
                  <span className="font-bold text-white">{item.pct}%</span>
                  {item.delta !== null && item.delta !== 0 && (
                    <span className={`block text-[9px] ${item.delta > 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                      {item.delta > 0 ? '+' : ''}{item.delta}% QoQ
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 5-Pillar Scorecard Grid (with integrated progress bars, dynamic weights) */}
      <div className="grid grid-cols-1 md:grid-cols-5 gap-3 mt-4 text-xs">
        {/* Pillar 1 */}
        {(() => {
          const p = pillars?.pillar_1_market_regime;
          const s = Number(p?.score || 0);
          const w = Number(p?.weight || 15);
          const pct = Math.min(100, Math.round((s / w) * 100));
          const barCls = pct >= 85 ? 'bg-emerald-500' : pct >= 65 ? 'bg-blue-600' : 'bg-amber-500';
          return (
            <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-gray-400 font-semibold text-[11px]">1. Market Regime</span>
                <span className="font-mono font-bold text-white">{s}/{w}</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-[#1b2336] overflow-hidden mb-2.5">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <div className="text-[11px] text-gray-300 space-y-1">
                <p className="text-emerald-400 font-medium">
                  ✓ {p?.details?.nifty_trend}
                </p>
                {p?.details?.trend_strength && (
                  <p className="text-gray-400">
                    Strength: {p.details.trend_strength}
                  </p>
                )}
              </div>
            </div>
          );
        })()}

        {/* Pillar 2 */}
        {(() => {
          const p = pillars?.pillar_2_sector_momentum;
          const s = Number(p?.score || 0);
          const w = Number(p?.weight || 15);
          const pct = Math.min(100, Math.round((s / w) * 100));
          const barCls = pct >= 85 ? 'bg-emerald-500' : pct >= 65 ? 'bg-blue-600' : 'bg-amber-500';
          return (
            <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-gray-400 font-semibold text-[11px]">2. Relative Strength</span>
                <span className="font-mono font-bold text-white">{s}/{w}</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-[#1b2336] overflow-hidden mb-2.5">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <div className="text-[11px] text-gray-300 space-y-1">
                <p className="text-emerald-400 font-medium">
                  ✓ RS: {p?.details?.relative_strength_vs_nifty ?? '—'}x vs Nifty
                </p>
                <p className="text-gray-400 text-[10px]">
                  {formatHorizon(p?.details?.quadrant)}
                </p>
              </div>
            </div>
          );
        })()}

        {/* Pillar 3 */}
        {(() => {
          const p = pillars?.pillar_3_technical_structure;
          const s = Number(p?.score || 0);
          const w = Number(p?.weight || 25);
          const pct = Math.min(100, Math.round((s / w) * 100));
          const barCls = pct >= 85 ? 'bg-emerald-500' : pct >= 65 ? 'bg-blue-600' : 'bg-amber-500';
          return (
            <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-gray-400 font-semibold text-[11px]">3. Technicals</span>
                <span className="font-mono font-bold text-white">{s}/{w}</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-[#1b2336] overflow-hidden mb-2.5">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <div className="text-[11px] text-gray-300 space-y-1">
                <p className="text-emerald-400 font-medium">
                  ✓ {p?.details?.supertrend}
                </p>
                <p className="text-gray-400">
                  RSI: {p?.details?.rsi_14}
                </p>
                <p className="text-gray-400">
                  Volume: {p?.details?.volume_surge}
                </p>
              </div>
            </div>
          );
        })()}

        {/* Pillar 4 */}
        {(() => {
          const p = pillars?.pillar_4_institutional_footprint;
          const s = Number(p?.score || 0);
          const w = Number(p?.weight || 25);
          const pct = Math.min(100, Math.round((s / w) * 100));
          const barCls = pct >= 85 ? 'bg-emerald-500' : pct >= 65 ? 'bg-blue-600' : 'bg-amber-500';
          return (
            <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-gray-400 font-semibold text-[11px]">4. Delivery & Smart Money</span>
                <span className="font-mono font-bold text-white">{s}/{w}</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-[#1b2336] overflow-hidden mb-2.5">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <div className="text-[11px] text-gray-300 space-y-1">
                <p className="text-emerald-400 font-medium">
                  ✓ {p?.details?.delivery_percentage}
                </p>
                <p className="text-gray-400 text-[10px]">
                  {p?.details?.vwap_flow || p?.details?.option_pcr}
                </p>
              </div>
            </div>
          );
        })()}

        {/* Pillar 5 */}
        {(() => {
          const p = pillars?.pillar_5_fundamental_health;
          const s = Number(p?.score || 0);
          const w = Number(p?.weight || 20);
          const pct = Math.min(100, Math.round((s / w) * 100));
          const barCls = pct >= 85 ? 'bg-emerald-500' : pct >= 65 ? 'bg-blue-600' : 'bg-amber-500';
          return (
            <div className="bg-[#0f1422] border border-[#1b2336] rounded-lg p-3">
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-gray-400 font-semibold text-[11px]">5. Fundamentals</span>
                <span className="font-mono font-bold text-white">{s}/{w}</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-[#1b2336] overflow-hidden mb-2.5">
                <div className={`h-full rounded-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <div className="text-[11px] text-gray-300 space-y-1">
                <p className="text-emerald-400 font-medium">
                  ✓ YoY PAT: {p?.details?.pat_growth_yoy}
                </p>
                <p className="text-gray-400 text-[10px]">
                  {p?.details?.earnings_calendar || p?.details?.earnings_cushion}
                </p>
              </div>
            </div>
          );
        })()}
      </div>

      {/* Minervini VCP & CANSLIM Reverse-Engineered Section */}
      <div className="mt-4 pt-4 border-t border-[#1b2336] grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
        {/* VCP Box */}
        <div className="bg-[#111726] border border-[#20293d] rounded-lg p-3">
          <div className="flex items-center justify-between mb-1.5">
            <span className="font-bold text-emerald-400 text-[11px] uppercase tracking-wider flex items-center gap-1">
              Mark Minervini VCP
            </span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-bold">
              {formatHorizon(minervini_vcp?.execution_state || 'READY')}
            </span>
          </div>
          <div className="space-y-1 text-[11px] text-gray-300">
            <p><strong>Contractions:</strong> <span className="font-mono text-white">{minervini_vcp?.contractions}</span></p>
            <p><strong>Pivot Buy Point:</strong> <span className="font-mono text-emerald-400 font-bold">₹{minervini_vcp?.pivot_buy_point}</span></p>
            <p className="text-gray-400 text-[10px]">{minervini_vcp?.volume_dryup_pct}</p>
          </div>
        </div>

        {/* Trend Template Box */}
        <div className="bg-[#111726] border border-[#20293d] rounded-lg p-3">
          <div className="flex items-center justify-between mb-1.5">
            <span className="font-bold text-blue-400 text-[11px] uppercase tracking-wider">
              8-Point Trend Template
            </span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 font-bold">
              {trend_template?.passed_criteria_count} Passed
            </span>
          </div>
          <div className="space-y-1 text-[11px] text-gray-300">
            <p><strong>Stage:</strong> <span className="text-white">{trend_template?.is_stage_2_uptrend ? 'Confirmed Stage 2 Uptrend' : 'Stage 1 Base'}</span></p>
            <p><strong>Relative Strength Rank:</strong> <span className="font-mono text-emerald-400 font-bold">{trend_template?.rs_rank}/99</span></p>
            <p className="text-gray-400 text-[10px]">+{trend_template?.pct_above_52w_low}% above 52w low</p>
          </div>
        </div>

        {/* CANSLIM & Stockbee Box */}
        <div className="bg-[#111726] border border-[#20293d] rounded-lg p-3">
          <div className="flex items-center justify-between mb-1.5">
            <span className="font-bold text-amber-400 text-[11px] uppercase tracking-wider">
              {"William O'Neil CANSLIM"}
            </span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 font-bold">
              {canslim?.canslim_composite_score}/100
            </span>
          </div>
          <div className="space-y-1 text-[11px] text-gray-300">
            <p><strong>Quarterly Growth:</strong> <span className="text-emerald-400 font-mono font-bold">{canslim?.quarterly_eps_growth}</span></p>
            <p><strong>Rating:</strong> <span className="text-white">{canslim?.canslim_grade}</span></p>
            <p className="text-gray-400 text-[10px]">{stockbee?.setup_type}: {stockbee?.volume_multiple}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
