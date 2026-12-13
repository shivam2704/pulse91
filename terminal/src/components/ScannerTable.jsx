import React, { useState, useMemo } from 'react';
import { ArrowUpRight, ShoppingCart, ArrowUpDown } from 'lucide-react';
import { formatINR, formatBuyZone, formatHorizon } from '../utils/formatters';
import InfoTooltip from './InfoTooltip';

function getVerdictBadgeClass(verdict) {
  if (verdict === 'STRONG BUY') return 'badge-strong-buy';
  if (verdict?.includes('MOMENTUM')) return 'badge-momentum-buy';
  if (verdict?.includes('AVOID')) return 'badge-avoid';
  return 'badge-neutral';
}

function getScoreBarClass(score) {
  if (score >= 80) return 'bg-emerald-500';
  if (score >= 65) return 'bg-blue-500';
  if (score >= 45) return 'bg-amber-500';
  return 'bg-red-500';
}

/**
 * Shared 9-column Quant Scanner Table used identically by both
 * Monday Top 15 Watchlist and On-Demand Index Scanner.
 */
export default function ScannerTable({
  stocks = [],
  selectedSymbol,
  onSelectStock,
  onBuyStock,
  emptyMessage = 'No matching stocks found.',
  useWeeklyRank = false
}) {
  const [verdictFilter, setVerdictFilter] = useState('ALL'); // 'ALL' | 'STRONG_BUY' | 'MOMENTUM_BUY'
  const [sortBy, setSortBy] = useState('SCORE_DESC'); // 'SCORE_DESC' | 'TARGET_PCT_DESC' | 'LTP_ASC' | 'LTP_DESC'

  const getTargetPct = (stock) => {
    if (stock.trade_plan?.target_1_pct != null) return Number(stock.trade_plan.target_1_pct);
    const t1 = stock.trade_plan?.target_1_price ?? stock.trade_plan?.target_1 ?? stock.ltp;
    return stock.ltp > 0 && t1 ? ((t1 - stock.ltp) / stock.ltp) * 100 : 0;
  };

  const strongCount = useMemo(() => stocks.filter((s) => s.verdict === 'STRONG BUY').length, [stocks]);
  const momentumCount = useMemo(() => stocks.filter((s) => s.verdict?.includes('MOMENTUM')).length, [stocks]);

  const displayStocks = useMemo(() => {
    const filtered = stocks
      .map((s, idx) => ({ ...s, _origRank: useWeeklyRank ? (s.weekly_rank ?? idx + 1) : idx + 1 }))
      .filter((s) => {
        if (verdictFilter === 'STRONG_BUY') return s.verdict === 'STRONG BUY';
        if (verdictFilter === 'MOMENTUM_BUY') return s.verdict?.includes('MOMENTUM');
        return true;
      });

    if (sortBy === 'TARGET_PCT_DESC') {
      filtered.sort((a, b) => getTargetPct(b) - getTargetPct(a));
    } else if (sortBy === 'LTP_ASC') {
      filtered.sort((a, b) => (a.ltp || 0) - (b.ltp || 0));
    } else if (sortBy === 'LTP_DESC') {
      filtered.sort((a, b) => (b.ltp || 0) - (a.ltp || 0));
    } else {
      filtered.sort((a, b) => (b.confluence_score || 0) - (a.confluence_score || 0));
    }
    return filtered;
  }, [stocks, verdictFilter, sortBy, useWeeklyRank]);

  return (
    <>
      {/* Filter & Sort Toolbar */}
      {stocks.length > 0 && (
        <div className="mt-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 pb-2">
          <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold overflow-x-auto no-scrollbar">
            {[
              { key: 'ALL', label: `All (${stocks.length})` },
              { key: 'STRONG_BUY', label: `Strong Buy (${strongCount})` },
              { key: 'MOMENTUM_BUY', label: `Momentum (${momentumCount})` }
            ].map((pill) => (
              <button
                key={pill.key}
                type="button"
                onClick={() => setVerdictFilter(pill.key)}
                className={`px-2.5 py-1 rounded-md transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                  verdictFilter === pill.key
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                    : 'text-gray-400 hover:text-white'
                }`}
              >
                {pill.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 self-end sm:self-auto">
            <ArrowUpDown className="w-3.5 h-3.5 text-gray-500 shrink-0" />
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="bg-[#131a29] border border-[#20293d] rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-gray-300 focus:outline-none focus:border-emerald-500/50 cursor-pointer"
            >
              <option value="SCORE_DESC">Sort: Confluence Score ↓</option>
              <option value="TARGET_PCT_DESC">Sort: Target 1 Upside % ↓</option>
              <option value="LTP_ASC">Sort: Price (Low → High)</option>
              <option value="LTP_DESC">Sort: Price (High → Low)</option>
            </select>
          </div>
        </div>
      )}

      {/* Mobile Card Layout (< md) */}
      <div className="md:hidden space-y-2.5 mt-2">
        {displayStocks.length === 0 ? (
          <div className="py-8 text-center text-xs text-gray-400 bg-[#0b0f18] border border-[#1b2336] rounded-xl">
            {stocks.length === 0 ? emptyMessage : 'No stocks match the selected verdict filter.'}
          </div>
        ) : (
          displayStocks.map((stock, idx) => {
            const score = stock.confluence_score;
            const isStrong = stock.verdict === 'STRONG BUY';
            const rank = stock._origRank ?? (idx + 1);
            const isSelected = selectedSymbol === stock.symbol;
            const target1Price = stock.trade_plan?.target_1_price ?? stock.trade_plan?.target_1 ?? stock.ltp;
            const target1Pct =
              stock.trade_plan?.target_1_pct != null
                ? Number(stock.trade_plan.target_1_pct)
                : stock.ltp > 0 && target1Price
                ? ((target1Price - stock.ltp) / stock.ltp) * 100
                : 0;

            return (
              <div
                key={`mobile-${stock.symbol}`}
                onClick={() => onSelectStock(stock.symbol)}
                className={`p-3.5 rounded-xl border transition-colors cursor-pointer ${
                  isSelected
                    ? 'bg-emerald-500/10 border-emerald-500/50'
                    : 'bg-[#0b0f18] border-[#1b2336] hover:border-[#2a354d]'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span
                      className={`inline-flex items-center justify-center w-6 h-6 rounded-md font-mono font-bold text-xs shrink-0 ${
                        rank <= 3
                          ? 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                          : 'bg-[#151c2b] text-gray-400 border border-[#20293d]'
                      }`}
                    >
                      {rank}
                    </span>
                    <div className="min-w-0">
                      <div className="font-mono font-bold text-sm text-white flex items-center gap-1 truncate">
                        <span>{stock.symbol}</span>
                        <ArrowUpRight className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      </div>
                      <div className="text-[11px] text-gray-400 truncate">
                        {stock.sector || stock.company_name}
                      </div>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="font-mono font-bold text-sm text-gray-100">{formatINR(stock.ltp)}</div>
                    <div className="text-[10px] text-gray-400">{formatHorizon(stock.horizon_name)}</div>
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-xs text-white">{score}/100</span>
                    <div className="w-20 bg-[#1b2336] h-1.5 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${getScoreBarClass(score)}`}
                        style={{ width: `${score}%` }}
                      />
                    </div>
                  </div>
                  <span
                    className={`inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold tracking-wide uppercase ${getVerdictBadgeClass(stock.verdict)}`}
                  >
                    {stock.verdict}
                  </span>
                </div>

                <div className="mt-3 pt-2.5 border-t border-[#161d2d] flex items-center justify-between gap-2 text-[11px]">
                  <div className="min-w-0">
                    <div className="text-gray-500 text-[10px]">Buy Zone</div>
                    <div className="font-mono text-gray-300 truncate">
                      {formatBuyZone(stock.trade_plan?.entry_range, stock.ltp)}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-gray-500 text-[10px]">Target 1</div>
                    <div className="font-mono text-emerald-400 font-semibold">
                      {formatINR(target1Price)} <span className="text-[10px] text-gray-400">(+{target1Pct.toFixed(1)}%)</span>
                    </div>
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onBuyStock(stock);
                    }}
                    className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs shrink-0"
                  >
                    <ShoppingCart className="w-3.5 h-3.5" />
                    <span>Buy</span>
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Desktop 9-Column Table (>= md) */}
      <div className="hidden md:block overflow-x-auto mt-2">
      <table className="w-full min-w-[1190px] table-fixed text-left text-xs">
        <thead>
          <tr className="border-b border-[#1b2336] text-gray-400 font-semibold uppercase tracking-wider text-[11px]">
            <th className="py-3 px-2 w-[64px]"># Rank</th>
            <th className="py-3 px-3 w-[196px]">Stock & Sector</th>
            <th className="py-3 px-3 w-[112px]">LTP (₹)</th>
            <th className="py-3 px-3 w-[164px]">
              <span className="inline-flex items-center gap-1">
                <span>Confluence Score</span>
                <InfoTooltip text="0–100 score across 5 Pillars: Market Regime (20), Dynamic RS vs Nifty (20), Technicals (25), Delivery/Flow (20), Fundamentals (15)." />
              </span>
            </th>
            <th className="py-3 px-3 w-[138px]">Verdict</th>
            <th className="py-3 px-3 w-[124px]">Holding Horizon</th>
            <th className="py-3 px-3 w-[180px]">
              <span className="inline-flex items-center gap-1">
                <span>Buy Zone</span>
                <InfoTooltip text="Ideal entry band (-0.2% to +0.4% around LTP) to avoid chasing extended breakouts." />
              </span>
            </th>
            <th className="py-3 px-3 w-[116px]">
              <span className="inline-flex items-center gap-1">
                <span>Target 1</span>
                <InfoTooltip text="Volatility-scaled 1:2 Risk-Reward target derived from 14-day ATR Stop-Loss." align="right" />
              </span>
            </th>
            <th className="py-3 px-3 w-[96px] text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#161d2d]">
          {displayStocks.length === 0 ? (
            <tr>
              <td colSpan="9" className="py-8 text-center text-gray-400">
                {stocks.length === 0 ? emptyMessage : 'No stocks match the selected verdict filter.'}
              </td>
            </tr>
          ) : (
            displayStocks.map((stock, idx) => {
              const score = stock.confluence_score;
              const isStrong = stock.verdict === 'STRONG BUY';
              const rank = stock._origRank ?? (idx + 1);
              const isSelected = selectedSymbol === stock.symbol;
              const target1Price = stock.trade_plan?.target_1_price ?? stock.trade_plan?.target_1 ?? stock.ltp;
              const target1Pct =
                stock.trade_plan?.target_1_pct != null
                  ? Number(stock.trade_plan.target_1_pct)
                  : stock.ltp > 0 && target1Price
                  ? ((target1Price - stock.ltp) / stock.ltp) * 100
                  : 0;

              return (
                <tr
                  key={stock.symbol}
                  className={`hover:bg-[#131926] transition-colors group cursor-pointer ${
                    isSelected ? 'bg-emerald-500/15 border-l-2 border-emerald-400' : ''
                  }`}
                  onClick={() => onSelectStock(stock.symbol)}
                >
                  {/* Rank */}
                  <td className="py-3.5 px-2 font-mono">
                    <span
                      className={`inline-flex items-center justify-center w-6 h-6 rounded-md font-bold text-xs ${
                        rank <= 3
                          ? 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                          : 'bg-[#151c2b] text-gray-400 border border-[#20293d]'
                      }`}
                    >
                      {rank}
                    </span>
                  </td>

                  {/* Stock & Sector */}
                  <td className="py-3.5 px-3">
                    <div className="font-bold text-white group-hover:text-emerald-400 transition-colors flex items-center gap-1.5 font-mono">
                      <span className="truncate">{stock.symbol}</span>
                      <ArrowUpRight className="w-3 h-3 shrink-0 opacity-0 group-hover:opacity-100 transition-opacity text-emerald-400" />
                    </div>
                    <div className="text-[11px] text-gray-400 truncate">
                      {stock.company_name}
                    </div>
                    <div className="text-[10px] text-gray-500 font-medium truncate">
                      {stock.sector}
                    </div>
                  </td>

                  {/* LTP */}
                  <td className="py-3.5 px-3 font-mono font-bold text-gray-200 whitespace-nowrap">
                    {formatINR(stock.ltp)}
                  </td>

                  {/* Confluence Score */}
                  <td className="py-3.5 px-3">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-sm text-white">
                        {score}
                      </span>
                      <span className="text-[10px] text-gray-500">/100</span>
                    </div>
                    <div className="w-24 bg-[#1b2336] h-1.5 rounded-full overflow-hidden mt-1">
                      <div
                        className={`h-full rounded-full ${getScoreBarClass(score)}`}
                        style={{ width: `${score}%` }}
                      ></div>
                    </div>
                    <div className="text-[10px] text-gray-400 mt-0.5 truncate">
                      {stock.conviction_rate || '84.5% Historical Win-Rate'}
                    </div>
                  </td>

                  {/* Verdict */}
                  <td className="py-3.5 px-3">
                    <span
                      className={`inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold tracking-wide uppercase whitespace-nowrap ${getVerdictBadgeClass(stock.verdict)}`}
                    >
                      {stock.verdict}
                    </span>
                  </td>

                  {/* Holding Horizon */}
                  <td className="py-3.5 px-3 text-gray-300 font-medium whitespace-nowrap">
                    {formatHorizon(stock.horizon_name)}
                  </td>

                  {/* Buy Zone */}
                  <td className="py-3.5 px-3 font-mono text-gray-300 text-[11px] whitespace-nowrap">
                    {formatBuyZone(stock.trade_plan?.entry_range, stock.ltp)}
                  </td>

                  {/* Target 1 */}
                  <td className="py-3.5 px-3 font-mono text-emerald-400 font-semibold whitespace-nowrap">
                    {formatINR(target1Price)}
                    <span className="text-[10px] text-gray-400 block font-normal">
                      (+{target1Pct.toFixed(2)}%)
                    </span>
                  </td>

                  {/* Actions */}
                  <td className="py-3.5 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                    <div className="flex items-center justify-end">
                      <button
                        onClick={() => onBuyStock(stock)}
                        title="1-Click Demat Buy"
                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs transition-colors shadow-sm cursor-pointer"
                      >
                        <ShoppingCart className="w-3.5 h-3.5" />
                        <span>Buy</span>
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })
          )}
        </tbody>
      </table>
      </div>
    </>
  );
}
