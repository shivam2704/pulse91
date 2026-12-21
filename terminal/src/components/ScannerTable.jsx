import React, { useState, useMemo, useRef } from 'react';
import {
  createColumnHelper,
  createSortedRowModel,
  columnVisibilityFeature,
  rowSortingFeature,
  sortFn_alphanumeric,
  sortFn_basic,
  tableFeatures,
  useTable,
} from '@tanstack/react-table';
import { ArrowUpRight, ShoppingCart, ArrowUpDown, LayoutGrid, List, ChevronDown, Star } from 'lucide-react';
import { formatINR, formatBuyZone, formatHorizon } from '../utils/formatters';
import InfoTooltip from './InfoTooltip';
import { Badge } from './ui/badge';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from './ui/table';

function getVerdictVariant(verdict) {
  if (verdict === 'STRONG BUY') return 'success';
  if (verdict?.includes('MOMENTUM')) return 'info';
  if (verdict?.includes('AVOID')) return 'destructive';
  return 'warning';
}

function formatVerdict(verdict) {
  if (!verdict) return 'NEUTRAL';
  if (String(verdict).toUpperCase().includes('NEUTRAL')) return 'NEUTRAL';
  return verdict;
}

function getScoreBarClass(score) {
  if (score >= 80) return 'bg-emerald-500';
  if (score >= 65) return 'bg-blue-500';
  if (score >= 45) return 'bg-amber-500';
  return 'bg-red-500';
}

function getScoreStrokeColor(score) {
  if (score >= 80) return '#10b981';
  if (score >= 65) return '#3b82f6';
  if (score >= 45) return '#f59e0b';
  return '#ef4444';
}

function getBuyZoneStatus(entryRange, ltp) {
  const price = Number(ltp);
  if (!Number.isFinite(price) || price <= 0) return null;
  let low = null;
  let high = null;
  if (typeof entryRange === 'string') {
    const nums = entryRange.replace(/₹|,/g, '').match(/\d+(?:\.\d+)?/g);
    if (nums && nums.length >= 2) {
      low = Number(nums[0]);
      high = Number(nums[1]);
    }
  }
  if (!Number.isFinite(low) || !Number.isFinite(high)) {
    low = price * 0.998;
    high = price * 1.004;
  }
  if (price > high) {
    return { label: 'Above zone', cls: 'bg-amber-500/15 text-amber-400 border-amber-500/30' };
  }
  if (price < low) {
    return { label: 'Below zone', cls: 'bg-sky-500/15 text-sky-400 border-sky-500/30' };
  }
  return null;
}

function getTarget1Data(stock) {
  const target1Price = stock.trade_plan?.target_1_price ?? stock.trade_plan?.target_1 ?? stock.ltp;
  const target1Pct =
    stock.trade_plan?.target_1_pct != null
      ? Number(stock.trade_plan.target_1_pct)
      : stock.ltp > 0 && target1Price
      ? ((target1Price - stock.ltp) / stock.ltp) * 100
      : 0;
  return { target1Price, target1Pct };
}

function getStopLossData(stock) {
  const slPrice = stock.trade_plan?.stop_loss_price ?? (stock.ltp ? Number((stock.ltp * 0.972).toFixed(2)) : 0);
  const slPct =
    stock.trade_plan?.stop_loss_pct != null
      ? Math.abs(Number(stock.trade_plan.stop_loss_pct))
      : stock.ltp > 0 && slPrice
      ? Math.abs(((stock.ltp - slPrice) / stock.ltp) * 100)
      : 0;
  return { slPrice, slPct };
}

function isCautionVerdict(verdict) {
  const v = String(verdict || '').toUpperCase();
  return v.includes('AVOID') || v.includes('BEARISH') || v.includes('SELL');
}

function ScoreRing({ score = 0 }) {
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  const r = 18;
  const circ = 2 * Math.PI * r;
  const offset = circ - (clamped / 100) * circ;
  const stroke = getScoreStrokeColor(clamped);

  return (
    <div className="relative w-12 h-12 flex items-center justify-center shrink-0">
      <svg className="w-12 h-12 -rotate-90" viewBox="0 0 44 44" aria-hidden="true">
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke="currentColor"
          strokeWidth="3.5"
          className="p91-ring-track"
        />
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.5s cubic-bezier(0.22, 1, 0.36, 1)' }}
        />
      </svg>
      <span className="absolute font-mono text-[11px] font-bold text-white">{clamped}</span>
    </div>
  );
}

// TanStack Table v9 feature bundle (defined at module scope for stable references)
const tableFeaturesConfig = tableFeatures({
  rowSortingFeature,
  columnVisibilityFeature,
  sortedRowModel: createSortedRowModel(),
  sortFns: {
    alphanumeric: sortFn_alphanumeric,
    basic: sortFn_basic,
  },
});

const columnHelper = createColumnHelper();

/**
 * Shared Quant Scanner Table powered by TanStack Table v9 + shadcn/ui Table & Badge.
 */
export default function ScannerTable({
  stocks = [],
  selectedSymbol,
  onSelectStock,
  onBuyStock,
  emptyMessage = 'No matching stocks found.',
  useWeeklyRank = false,
  isSandbox = true,
  isMarketOpen = true,
  watchlistSymbols = [],
  onToggleWatchlist = null,
}) {
  const buyLabel = isSandbox ? 'Paper Buy' : isMarketOpen === false ? 'Queue Order' : 'Buy';
  const [verdictFilter, setVerdictFilter] = useState('ALL'); // 'ALL' | 'STRONG_BUY' | 'MOMENTUM_BUY'
  const [sorting, setSorting] = useState([{ id: 'confluence_score', desc: true }]);
  const [viewMode, setViewMode] = useState('TABLE'); // 'TABLE' | 'CARDS'
  const [expandedScoreSymbol, setExpandedScoreSymbol] = useState(null);

  const onBuyStockRef = useRef(onBuyStock);
  onBuyStockRef.current = onBuyStock;
  const onToggleWatchlistRef = useRef(onToggleWatchlist);
  onToggleWatchlistRef.current = onToggleWatchlist;

  const strongCount = useMemo(() => stocks.filter((s) => s.verdict === 'STRONG BUY').length, [stocks]);
  const momentumCount = useMemo(() => stocks.filter((s) => s.verdict?.includes('MOMENTUM')).length, [stocks]);

  const filteredStocks = useMemo(() => {
    return stocks
      .map((s, idx) => ({
        ...s,
        _origRank: useWeeklyRank ? (s.weekly_rank ?? idx + 1) : idx + 1,
      }))
      .filter((s) => {
        if (verdictFilter === 'STRONG_BUY') return s.verdict === 'STRONG BUY';
        if (verdictFilter === 'MOMENTUM_BUY') return s.verdict?.includes('MOMENTUM');
        return true;
      });
  }, [stocks, verdictFilter, useWeeklyRank]);

  const allSameVerdict = useMemo(
    () => filteredStocks.length > 1 && filteredStocks.every((s) => s.verdict === filteredStocks[0].verdict),
    [filteredStocks]
  );

  const columns = useMemo(
    () => [
      columnHelper.accessor('_origRank', {
        id: 'rank',
        header: '#',
        meta: { thClass: 'w-[48px] text-center', tdClass: 'text-center' },
        cell: ({ row, table: tbl, getValue }) => {
          const rank = useWeeklyRank ? getValue() : (tbl.getSortedRowModel().rows.indexOf(row) + 1);
          return (
            <span
              className={`inline-flex items-center justify-center w-6 h-6 rounded-md font-mono font-bold text-[11px] ${
                rank <= 3
                  ? 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                  : 'bg-[#151c2b] text-gray-400 border border-[#20293d]'
              }`}
            >
              {rank}
            </span>
          );
        },
      }),
      columnHelper.accessor('symbol', {
        id: 'symbol',
        header: 'Stock & Sector',
        meta: { thClass: 'w-[178px]' },
        cell: ({ row }) => {
          const stock = row.original;
          return (
            <>
              <div className="font-bold text-white group-hover:text-blue-400 transition-colors flex items-center gap-1 font-mono leading-tight">
                <span className="truncate">{stock.symbol}</span>
                <ArrowUpRight className="w-3 h-3 shrink-0 opacity-0 group-hover:opacity-100 transition-opacity text-blue-400" />
              </div>
              <div className="text-[10px] text-gray-400 truncate leading-tight mt-0.5">
                {stock.company_name}
                {stock.sector && stock.sector !== 'Diversified' ? (
                  <span className="text-gray-500"> · {stock.sector}</span>
                ) : null}
              </div>
            </>
          );
        },
      }),
      columnHelper.accessor('ltp', {
        id: 'ltp',
        header: 'LTP (₹)',
        meta: { thClass: 'w-[96px] text-right', tdClass: 'font-mono text-right whitespace-nowrap' },
        cell: ({ row }) => {
          const stock = row.original;
          const dayChange = stock.day_change_pct != null ? Number(stock.day_change_pct) : null;
          return (
            <>
              <div className="font-bold text-gray-200 leading-tight">{formatINR(stock.ltp)}</div>
              {dayChange != null && (
                <div
                  className={`text-[10px] font-medium leading-tight mt-0.5 ${
                    dayChange > 0 ? 'text-emerald-400' : dayChange < 0 ? 'text-red-400' : 'text-gray-400'
                  }`}
                >
                  {dayChange > 0 ? '+' : ''}
                  {dayChange.toFixed(2)}%
                </div>
              )}
            </>
          );
        },
      }),
      columnHelper.accessor('confluence_score', {
        id: 'confluence_score',
        header: () => (
          <span className="inline-flex items-center justify-end gap-1">
            <span>Score</span>
            <InfoTooltip side="bottom" text="Click any score to inspect all 5 Pillars: Market Regime (20), Sector RS (20), Technicals (25), Delivery/Flow (20), Fundamentals (15)." />
          </span>
        ),
        meta: { thClass: 'w-[122px] text-right', tdClass: 'text-right' },
        cell: ({ row }) => {
          const stock = row.original;
          const score = stock.confluence_score;
          const isScoreExpanded = expandedScoreSymbol === stock.symbol;
          return (
            <div
              onClick={(e) => {
                e.stopPropagation();
                setExpandedScoreSymbol((prev) => (prev === stock.symbol ? null : stock.symbol));
              }}
              title="Click to inspect 5-Pillar score breakdown"
              className="cursor-pointer"
            >
              <div className="inline-flex items-baseline justify-end gap-1 leading-tight hover:opacity-80">
                <span className="font-mono font-bold text-[13px] text-white">{score}</span>
                <span className="text-[10px] text-gray-500 font-mono">/100</span>
                <ChevronDown
                  className={`w-3 h-3 text-gray-400 transition-transform self-center ${
                    isScoreExpanded ? 'rotate-180 text-emerald-400' : ''
                  }`}
                />
              </div>
              <div className="w-20 ml-auto bg-[#1b2336] h-1.5 rounded-full overflow-hidden mt-1">
                <div className={`h-full rounded-full ${getScoreBarClass(score)}`} style={{ width: `${score}%` }} />
              </div>
            </div>
          );
        },
      }),
      columnHelper.accessor('verdict', {
        id: 'verdict',
        header: 'Verdict',
        meta: { thClass: 'w-[134px]' },
        cell: ({ row }) => {
          const verdict = row.original.verdict;
          return (
            <Badge variant={getVerdictVariant(verdict)} title={verdict} className="max-w-full truncate">
              {formatVerdict(verdict)}
            </Badge>
          );
        },
      }),
      columnHelper.accessor('horizon_name', {
        id: 'horizon',
        header: 'Horizon',
        meta: { thClass: 'w-[96px]', tdClass: 'text-gray-300 font-medium whitespace-nowrap text-[11px]' },
        cell: ({ getValue }) => formatHorizon(getValue()),
      }),
      columnHelper.accessor((row) => row.trade_plan?.entry_range ?? '', {
        id: 'buy_zone',
        header: () => (
          <span className="inline-flex items-center gap-1">
            <span>Buy Zone</span>
            <InfoTooltip side="bottom" text="Ideal entry band (-0.2% to +0.4% around LTP) to avoid chasing extended breakouts." />
          </span>
        ),
        meta: { thClass: 'w-[156px]', tdClass: 'font-mono text-gray-300 text-[11px] whitespace-nowrap' },
        cell: ({ row }) => {
          const stock = row.original;
          const zoneStatus = getBuyZoneStatus(stock.trade_plan?.entry_range, stock.ltp);
          return (
            <>
              <div className="leading-tight">{formatBuyZone(stock.trade_plan?.entry_range, stock.ltp)}</div>
              {zoneStatus && (
                <span
                  className={`inline-block mt-0.5 px-1.5 py-0.2 rounded border text-[9px] font-sans font-semibold ${zoneStatus.cls}`}
                >
                  {zoneStatus.label}
                </span>
              )}
            </>
          );
        },
      }),
      columnHelper.accessor((row) => row.trade_plan?.stop_loss_price ?? 0, {
        id: 'stop_loss',
        header: () => (
          <span className="inline-flex items-center justify-end gap-1">
            <span>Stop-Loss</span>
            <InfoTooltip side="bottom" text="14-day ATR volatility-adjusted protective stop-loss below entry to cap downside risk." />
          </span>
        ),
        meta: { thClass: 'w-[100px] text-right', tdClass: 'font-mono text-right whitespace-nowrap' },
        cell: ({ row }) => {
          const { slPrice, slPct } = getStopLossData(row.original);
          return (
            <>
              <div className="font-semibold text-red-400 leading-tight">{formatINR(slPrice)}</div>
              <div className="text-[10px] text-gray-400 leading-tight mt-0.5">(-{slPct.toFixed(2)}%)</div>
            </>
          );
        },
      }),
      columnHelper.accessor((row) => getTarget1Data(row).target1Pct, {
        id: 'target_1',
        header: () => (
          <span className="inline-flex items-center justify-end gap-1">
            <span>Target 1</span>
            <InfoTooltip side="bottom" text="Volatility-scaled Risk-Reward target derived from 14-day ATR Stop-Loss." align="right" />
          </span>
        ),
        meta: { thClass: 'w-[96px] text-right', tdClass: 'font-mono text-right whitespace-nowrap' },
        cell: ({ row }) => {
          const { target1Price, target1Pct } = getTarget1Data(row.original);
          return (
            <>
              <div className="font-semibold text-emerald-400 leading-tight">{formatINR(target1Price)}</div>
              <div className="text-[10px] text-gray-400 leading-tight mt-0.5">(+{target1Pct.toFixed(2)}%)</div>
            </>
          );
        },
      }),
      columnHelper.display({
        id: 'actions',
        header: 'Action',
        meta: { thClass: 'w-[132px] text-right', tdClass: 'text-right' },
        cell: ({ row }) => {
          const stock = row.original;
          const caution = isCautionVerdict(stock.verdict);
          const isStarred = watchlistSymbols.includes(stock.symbol);
          return (
            <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
              {onToggleWatchlistRef.current && (
                <button
                  type="button"
                  onClick={() => onToggleWatchlistRef.current?.(stock.symbol)}
                  title={isStarred ? 'Remove from Watchlist & Alerts' : 'Star to Watchlist (Pivot & Score Alerts)'}
                  className={`p-1.5 rounded-md border transition-colors cursor-pointer ${
                    isStarred
                      ? 'bg-amber-500/15 border-amber-500/40 text-amber-400'
                      : 'bg-[#121724] border-[#1e2638] text-gray-500 hover:text-amber-300'
                  }`}
                >
                  <Star className={`w-3.5 h-3.5 ${isStarred ? 'fill-amber-400 text-amber-400' : ''}`} />
                </button>
              )}
              <button
                onClick={() => onBuyStockRef.current?.(stock)}
                title={
                  caution
                    ? `Caution: ${stock.verdict} setup — review Stop-Loss before entering`
                    : isSandbox
                    ? 'Execute Paper Trade in Sandbox'
                    : isMarketOpen === false
                    ? 'Queue Order for Next Market Open'
                    : '1-Click Demat Buy'
                }
                className={`flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold text-[11px] transition-colors cursor-pointer whitespace-nowrap ${
                  caution
                    ? 'p91-btn-muted border-gray-500/40 text-gray-400 hover:bg-gray-500/20 hover:text-gray-200'
                    : 'p91-btn-outline border-emerald-500/60 text-emerald-400 hover:bg-emerald-600 hover:text-white'
                }`}
              >
                <ShoppingCart className="w-3 h-3 shrink-0" />
                <span>{buyLabel}</span>
              </button>
            </div>
          );
        },
      }),
    ],
    [expandedScoreSymbol, buyLabel, isSandbox, isMarketOpen, watchlistSymbols]
  );

  const columnVisibility = useMemo(() => ({ verdict: !allSameVerdict }), [allSameVerdict]);

  const table = useTable({
    features: tableFeaturesConfig,
    columns,
    data: filteredStocks,
    state: {
      sorting,
      columnVisibility,
    },
    onSortingChange: setSorting,
  });

  const sortedRows = table.getRowModel().rows;
  const visibleColCount = table.getVisibleLeafColumns().length;

  const sortSelectValue = useMemo(() => {
    const active = sorting[0];
    if (!active) return 'SCORE_DESC';
    if (active.id === 'target_1' && active.desc) return 'TARGET_PCT_DESC';
    if (active.id === 'ltp' && !active.desc) return 'LTP_ASC';
    if (active.id === 'ltp' && active.desc) return 'LTP_DESC';
    return 'SCORE_DESC';
  }, [sorting]);

  const handleSortSelect = (val) => {
    if (val === 'TARGET_PCT_DESC') setSorting([{ id: 'target_1', desc: true }]);
    else if (val === 'LTP_ASC') setSorting([{ id: 'ltp', desc: false }]);
    else if (val === 'LTP_DESC') setSorting([{ id: 'ltp', desc: true }]);
    else setSorting([{ id: 'confluence_score', desc: true }]);
  };

  const filterPills = [
    { key: 'ALL', label: `All (${stocks.length})`, count: stocks.length },
    { key: 'STRONG_BUY', label: `Strong Buy (${strongCount})`, count: strongCount },
    { key: 'MOMENTUM_BUY', label: `Momentum (${momentumCount})`, count: momentumCount },
  ].filter((p) => p.key === 'ALL' || p.count > 0);

  return (
    <>
      {/* Filter & Sort Toolbar */}
      {stocks.length > 0 && (
        <div className="mt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold overflow-x-auto no-scrollbar">
              {filterPills.map((pill) => (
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
            {allSameVerdict && filteredStocks[0]?.verdict && (
              <Badge variant={getVerdictVariant(filteredStocks[0].verdict)}>
                All {formatVerdict(filteredStocks[0].verdict)}
              </Badge>
            )}
          </div>

            <div className="flex items-center gap-2 self-start sm:self-auto flex-wrap">
            <span className="hidden lg:inline-flex items-center px-2 py-1 rounded-md bg-[#131a29] border border-[#20293d] text-[11px] font-mono text-gray-300">
              Target R:R <strong className="ml-1 text-white">1:2.0</strong>
            </span>

            {/* Interactive View Switcher (Desktop) */}
            <div className="hidden md:flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold">
              <button
                type="button"
                onClick={() => setViewMode('TABLE')}
                title="Compact Quant Table"
                className={`flex items-center gap-1 px-2 py-1 rounded-md transition-all cursor-pointer ${
                  viewMode === 'TABLE'
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                    : 'text-gray-400 hover:text-white border border-transparent'
                }`}
              >
                <List className="w-3.5 h-3.5" />
                <span>Table</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode('CARDS')}
                title="Interactive Quant Matrix Cards"
                className={`flex items-center gap-1 px-2 py-1 rounded-md transition-all cursor-pointer ${
                  viewMode === 'CARDS'
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                    : 'text-gray-400 hover:text-white border border-transparent'
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                <span>Matrix</span>
              </button>
            </div>

            <div className={`items-center gap-1.5 ${viewMode === 'CARDS' ? 'flex' : 'flex md:hidden'}`}>
              <ArrowUpDown className="w-3.5 h-3.5 text-gray-500 shrink-0" />
              <select
                value={sortSelectValue}
                onChange={(e) => handleSortSelect(e.target.value)}
                className="bg-[#131a29] border border-[#20293d] rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-gray-300 focus:outline-none focus:border-slate-400 cursor-pointer"
              >
                <option value="SCORE_DESC">Sort: Confluence Score ↓</option>
                <option value="TARGET_PCT_DESC">Sort: Target 1 Upside % ↓</option>
                <option value="LTP_ASC">Sort: Price (Low → High)</option>
                <option value="LTP_DESC">Sort: Price (High → Low)</option>
              </select>
            </div>
          </div>
        </div>
      )}

      {/* Mobile Card Layout (< md) */}
      <div className="md:hidden space-y-2.5 mt-2">
        {sortedRows.length === 0 ? (
          <div className="py-8 text-center text-xs text-gray-400 bg-[#0f1422] border border-[#1b2336] rounded-xl">
            {stocks.length === 0 ? emptyMessage : 'No stocks match the selected verdict filter.'}
          </div>
        ) : (
          sortedRows.map((row) => {
            const stock = row.original;
            const score = stock.confluence_score;
            const rank = stock._origRank;
            const isSelected = selectedSymbol === stock.symbol;
            const caution = isCautionVerdict(stock.verdict);
            const { target1Price, target1Pct } = getTarget1Data(stock);
            const { slPrice, slPct } = getStopLossData(stock);
            const dayChange = stock.day_change_pct != null ? Number(stock.day_change_pct) : null;

            return (
              <div
                key={`mobile-${stock.symbol}`}
                onClick={() => onSelectStock(stock.symbol)}
                className={`p-3 rounded-xl border transition-colors cursor-pointer ${
                  isSelected
                    ? 'bg-emerald-500/10 border-emerald-500/50'
                    : 'bg-[#0f1422] border-[#1b2336] hover:border-[#2a354d]'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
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
                        <ArrowUpRight className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                      </div>
                      <div className="text-[11px] text-gray-400 truncate">
                        {stock.company_name}
                        {stock.sector && stock.sector !== 'Diversified' ? ` · ${stock.sector}` : ''}
                      </div>
                    </div>
                  </div>
                  <div className="text-right shrink-0 font-mono">
                    <div className="font-bold text-sm text-gray-100">{formatINR(stock.ltp)}</div>
                    {dayChange != null && (
                      <div className={`text-[10px] font-medium ${
                        dayChange > 0 ? 'text-emerald-400' : dayChange < 0 ? 'text-red-400' : 'text-gray-400'
                      }`}>
                        {dayChange > 0 ? '+' : ''}{dayChange.toFixed(2)}%
                      </div>
                    )}
                  </div>
                </div>

                <div className="mt-2.5 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-xs text-white">{score}/100</span>
                    <div className="w-20 bg-[#1b2336] h-1.5 rounded-full overflow-hidden">
                      <div className={`h-full rounded-full ${getScoreBarClass(score)}`} style={{ width: `${score}%` }} />
                    </div>
                  </div>
                  <Badge variant={getVerdictVariant(stock.verdict)}>{formatVerdict(stock.verdict)}</Badge>
                </div>

                <div className="mt-2.5 bg-[#090d16] border border-[#192236] rounded-lg p-2.5 space-y-2 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-gray-500 text-[10px] shrink-0">Buy Zone</span>
                    <span className="font-mono text-gray-200 font-medium text-right">
                      {formatBuyZone(stock.trade_plan?.entry_range, stock.ltp)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 pt-1.5 border-t border-[#182134]">
                    <div className="min-w-0">
                      <div className="text-gray-500 text-[10px]">Stop-Loss</div>
                      <div className="font-mono text-red-400 font-semibold">
                        {formatINR(slPrice)} <span className="text-[9px] text-gray-400">(-{slPct.toFixed(1)}%)</span>
                      </div>
                    </div>
                    <div className="text-right min-w-0">
                      <div className="text-gray-500 text-[10px]">Target 1</div>
                      <div className="font-mono text-emerald-400 font-semibold">
                        {formatINR(target1Price)} <span className="text-[9px] text-gray-400">(+{target1Pct.toFixed(1)}%)</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="mt-2.5 flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-gray-400">{formatHorizon(stock.horizon_name)}</span>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onBuyStock(stock);
                    }}
                    className={`flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold text-xs shrink-0 ${
                      caution
                        ? 'p91-btn-muted border-gray-500/40 text-gray-400 hover:bg-gray-500/20 hover:text-gray-200'
                        : 'p91-btn-outline border-emerald-500/60 text-emerald-400 hover:bg-emerald-600 hover:text-white'
                    }`}
                  >
                    <ShoppingCart className="w-3.5 h-3.5" />
                    <span>{buyLabel}</span>
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Desktop Interactive Quant Matrix Cards View (>= md when viewMode === 'CARDS') */}
      {viewMode === 'CARDS' && (
        <div className="hidden md:grid grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3.5 mt-3">
          {sortedRows.length === 0 ? (
            <div className="col-span-full py-10 text-center text-xs text-gray-400 bg-[#0f1422] border border-[#1b2336] rounded-xl">
              {stocks.length === 0 ? emptyMessage : 'No stocks match the selected verdict filter.'}
            </div>
          ) : (
            sortedRows.map((row) => {
              const stock = row.original;
              const score = stock.confluence_score;
              const rank = stock._origRank;
              const isSelected = selectedSymbol === stock.symbol;
              const caution = isCautionVerdict(stock.verdict);
              const { target1Price, target1Pct } = getTarget1Data(stock);
              const { slPrice, slPct } = getStopLossData(stock);
              const dayChange = stock.day_change_pct != null ? Number(stock.day_change_pct) : null;

              return (
                <div
                  key={`card-${stock.symbol}`}
                  onClick={() => onSelectStock(stock.symbol)}
                  className={`p91-interactive rounded-xl p-4 border cursor-pointer flex flex-col justify-between gap-3 group ${
                    isSelected
                      ? 'bg-emerald-500/10 border-emerald-500/60 shadow-md'
                      : 'bg-[#0f1422] border-[#1b2336] hover:border-emerald-500/40'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex items-center justify-center w-5 h-5 rounded font-mono font-bold text-[10px] shrink-0 ${
                            rank <= 3
                              ? 'bg-amber-500/20 text-amber-400 border border-amber-500/40'
                              : 'bg-[#151c2b] text-gray-400 border border-[#20293d]'
                          }`}
                        >
                          #{rank}
                        </span>
                        <span className="font-mono font-bold text-sm text-white group-hover:text-blue-400 transition-colors truncate">
                          {stock.symbol}
                        </span>
                        <ArrowUpRight className="w-3.5 h-3.5 text-blue-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
                      </div>
                      <p className="text-[11px] text-gray-400 truncate mt-1">{stock.company_name}</p>
                      {stock.sector && stock.sector !== 'Diversified' && (
                        <span className="inline-block mt-1.5 text-[10px] font-medium px-2 py-0.5 rounded bg-[#141a29] border border-[#20293d] text-gray-300 truncate max-w-full">
                          {stock.sector}
                        </span>
                      )}
                    </div>
                    <ScoreRing score={score} />
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-1">
                    <div>
                      <div className="text-[10px] text-gray-500 uppercase tracking-wider font-semibold">LTP</div>
                      <div className="flex items-baseline gap-1.5 font-mono">
                        <span className="font-bold text-base text-white">{formatINR(stock.ltp)}</span>
                        {dayChange != null && (
                          <span className={`text-[10px] font-medium ${
                            dayChange > 0 ? 'text-emerald-400' : dayChange < 0 ? 'text-red-400' : 'text-gray-400'
                          }`}>
                            {dayChange > 0 ? '+' : ''}{dayChange.toFixed(2)}%
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="text-right">
                      <Badge variant={getVerdictVariant(stock.verdict)}>{formatVerdict(stock.verdict)}</Badge>
                      <div className="text-[10px] text-gray-400 mt-1 font-medium">
                        {formatHorizon(stock.horizon_name)}
                      </div>
                    </div>
                  </div>

                  <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5 grid grid-cols-3 gap-2 text-[11px]">
                    <div className="min-w-0">
                      <div className="text-[10px] text-gray-500">Buy Zone</div>
                      <div className="font-mono font-semibold text-gray-200 truncate">
                        {formatBuyZone(stock.trade_plan?.entry_range, stock.ltp)}
                      </div>
                    </div>
                    <div className="text-right min-w-0">
                      <div className="text-[10px] text-gray-500">Stop-Loss</div>
                      <div className="font-mono font-bold text-red-400 truncate">
                        {formatINR(slPrice)} <span className="text-[9px] font-normal text-gray-400">(-{slPct.toFixed(1)}%)</span>
                      </div>
                    </div>
                    <div className="text-right min-w-0">
                      <div className="text-[10px] text-gray-500">Target 1</div>
                      <div className="font-mono font-bold text-emerald-400 truncate">
                        {formatINR(target1Price)} <span className="text-[9px] font-normal">(+{target1Pct.toFixed(1)}%)</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-1" onClick={(e) => e.stopPropagation()}>
                    <span className="text-[10px] text-gray-400 font-mono truncate">
                      {stock.conviction_rate || stock.holding_horizon || ''}
                    </span>
                    <button
                      type="button"
                      onClick={() => onBuyStock(stock)}
                      title={caution ? `Caution: ${stock.verdict} setup — review Stop-Loss before entering` : undefined}
                      className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold text-xs transition-colors cursor-pointer shrink-0 ${
                        caution
                          ? 'p91-btn-muted border-gray-500/40 text-gray-400 hover:bg-gray-500/20 hover:text-gray-200'
                          : 'p91-btn-outline border-emerald-500/60 text-emerald-400 hover:bg-emerald-600 hover:text-white'
                      }`}
                    >
                      <ShoppingCart className="w-3.5 h-3.5" />
                      <span>{buyLabel}</span>
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Desktop Compact Quant Table (>= md) powered by TanStack Table v9 + shadcn Table */}
      {viewMode === 'TABLE' && (
        <div className="hidden md:block overflow-x-auto overflow-y-auto [scrollbar-gutter:stable] max-h-[calc(100vh-235px)] mt-1 rounded-lg">
          <Table className="min-w-[1000px] table-fixed">
            <TableHeader>
              {table.getHeaderGroups().map((headerGroup) => (
                <TableRow key={headerGroup.id} className="hover:bg-transparent">
                  {headerGroup.headers.map((header) => {
                    const canSort = header.column.getCanSort();
                    const sortDir = header.column.getIsSorted();
                    const meta = header.column.columnDef.meta || {};
                    return (
                      <TableHead
                        key={header.id}
                        onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                        className={`${meta.thClass || ''} ${canSort ? 'cursor-pointer select-none' : ''}`}
                      >
                        {header.isPlaceholder ? null : (
                          <span className="inline-flex items-center gap-1">
                            <table.FlexRender header={header} />
                            {canSort && (
                              <span className="inline-block w-2.5 text-center text-[9px]">
                                {sortDir === 'asc' ? '↑' : sortDir === 'desc' ? '↓' : ''}
                              </span>
                            )}
                          </span>
                        )}
                      </TableHead>
                    );
                  })}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {sortedRows.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={visibleColCount} className="py-8 text-center text-gray-400">
                    {stocks.length === 0 ? emptyMessage : 'No stocks match the selected verdict filter.'}
                  </TableCell>
                </TableRow>
              ) : (
                sortedRows.map((row) => {
                  const stock = row.original;
                  const isSelected = selectedSymbol === stock.symbol;
                  const isScoreExpanded = expandedScoreSymbol === stock.symbol;
                  const pillarList = stock.pillars ? Object.values(stock.pillars) : [];

                  return (
                    <React.Fragment key={row.id}>
                      <TableRow
                        className={`group cursor-pointer ${
                          isSelected ? 'bg-emerald-500/15 border-l-2 border-emerald-400' : ''
                        }`}
                        onClick={() => onSelectStock(stock.symbol)}
                      >
                        {row.getVisibleCells().map((cell) => {
                          const meta = cell.column.columnDef.meta || {};
                          return (
                            <TableCell key={cell.id} className={meta.tdClass || ''}>
                              <table.FlexRender cell={cell} />
                            </TableCell>
                          );
                        })}
                      </TableRow>

                      {/* Inline 5-Pillar Score Breakdown Drawer */}
                      {isScoreExpanded && (
                        <TableRow className="bg-[#090d16] hover:bg-[#090d16]">
                          <TableCell colSpan={visibleColCount} className="px-4 py-3">
                            <div className="flex flex-col gap-2.5">
                              <div className="flex items-center justify-between text-[11px]">
                                <span className="font-semibold text-white">
                                  {stock.symbol} — 5-Pillar Confluence Breakdown ({stock.confluence_score}/100)
                                </span>
                                <button
                                  type="button"
                                  onClick={() => onSelectStock(stock.symbol)}
                                  className="text-emerald-400 hover:underline font-medium cursor-pointer"
                                >
                                  Open Full Deep-Dive & Chart →
                                </button>
                              </div>
                              {pillarList.length > 0 ? (
                                <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5">
                                  {pillarList.map((p, pIdx) => {
                                    const pct = p.weight ? Math.round((p.score / p.weight) * 100) : 0;
                                    return (
                                      <div key={pIdx} className="bg-[#0c101a] border border-[#1b2336] rounded-lg p-2">
                                        <div className="flex items-center justify-between gap-1 text-[10px]">
                                          <span className="font-semibold text-gray-300 truncate">{p.name}</span>
                                          <span className="font-mono font-bold text-white shrink-0">
                                            {p.score}/{p.weight}
                                          </span>
                                        </div>
                                        <div className="w-full bg-[#1b2336] h-1.5 rounded-full overflow-hidden mt-1.5">
                                          <div
                                            className={`h-full rounded-full ${p.passed ? 'bg-emerald-500' : 'bg-amber-500'}`}
                                            style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                                          />
                                        </div>
                                        {p.details && typeof p.details === 'string' && (
                                          <p className="text-[10px] text-gray-400 mt-1 line-clamp-2">{p.details}</p>
                                        )}
                                        {p.details && typeof p.details === 'object' && !Array.isArray(p.details) && (
                                          <div className="mt-1.5 space-y-0.5 text-[10px] text-gray-400">
                                            {Object.entries(p.details).slice(0, 3).map(([k, v]) => (
                                              <div key={k} className="truncate" title={`${k.replace(/_/g, ' ')}: ${String(v)}`}>
                                                <span className="text-gray-500 capitalize">{k.replace(/_/g, ' ')}:</span>{' '}
                                                <span className="text-gray-300">{String(v)}</span>
                                              </div>
                                            ))}
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                              ) : (
                                <div className="flex flex-wrap items-center gap-3 text-[11px] text-gray-400">
                                  <span>
                                    Conviction: <strong className="text-white">{stock.conviction_rate || 'High'}</strong>
                                  </span>
                                  {stock.strategy_tags?.length > 0 && (
                                    <span>
                                      Signals: <strong className="text-emerald-400">{stock.strategy_tags.join(', ')}</strong>
                                    </span>
                                  )}
                                </div>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
