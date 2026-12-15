import React, { useState, useMemo } from 'react';
import { Calendar, RefreshCw, PieChart as PieChartIcon, Trophy } from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, Cell, LabelList } from 'recharts';
import ScannerTable from './ScannerTable';
import InfoTooltip from './InfoTooltip';
import { api } from '../services/api';

export default function MondayTop15Panel({
  mondayData,
  searchQuery,
  onSelectStock,
  onOpenWhatsApp,
  onOpenOrder,
  onRefreshMonday,
  isRefreshing,
  selectedSymbol,
  isSandbox = true,
  isMarketOpen = true,
  watchlistSymbols = [],
  onToggleWatchlist = null
}) {
  const allPicks = mondayData?.picks || [];
  const [showSectorSplit, setShowSectorSplit] = useState(false);
  const [showTrackRecord, setShowTrackRecord] = useState(false);
  const [trackRecord, setTrackRecord] = useState(null);
  const [isLoadingTrack, setIsLoadingTrack] = useState(false);

  const handleToggleTrackRecord = async () => {
    const next = !showTrackRecord;
    setShowTrackRecord(next);
    if (next && !trackRecord) {
      setIsLoadingTrack(true);
      try {
        const res = await api.scan.getMondayTrackRecord(8);
        if (res?.success) setTrackRecord(res);
      } catch {}
      finally {
        setIsLoadingTrack(false);
      }
    }
  };

  const sectorSplitData = useMemo(() => {
    const counts = {};
    allPicks.forEach((p) => {
      const raw = p.sector && p.sector !== 'Diversified' ? p.sector : 'Other / Broad';
      counts[raw] = (counts[raw] || 0) + 1;
    });
    const palette = ['#2563eb', '#10b981', '#0ea5e9', '#6366f1', '#f59e0b', '#64748b'];
    return Object.entries(counts)
      .map(([sector, count], idx) => {
        const pct = allPicks.length ? Math.round((count / allPicks.length) * 100) : 0;
        return {
          sector,
          count,
          pct,
          label: `${count} (${pct}%)`,
          color: palette[idx % palette.length],
        };
      })
      .sort((a, b) => b.count - a.count);
  }, [allPicks]);
  const picks = allPicks.filter(p => {
    if (!searchQuery?.trim()) return true;
    const q = searchQuery.toLowerCase().trim();
    return (
      p.symbol?.toLowerCase().includes(q) ||
      p.company_name?.toLowerCase().includes(q) ||
      p.sector?.toLowerCase().includes(q)
    );
  });
  const rawSectors = mondayData?.top_outperforming_sectors || [];
  const topSectors = rawSectors.filter((s) => !String(s).toLowerCase().startsWith('diversified'));
  const generatedLabel = (() => {
    const rawTs = mondayData?.scan_timestamp || mondayData?.generated_at || mondayData?.timestamp || mondayData?.scan_time;
    if (rawTs) {
      const d = new Date(rawTs);
      if (!Number.isNaN(d.getTime())) {
        return d.toLocaleString('en-IN', {
          weekday: 'short',
          day: '2-digit',
          month: 'short',
          hour: '2-digit',
          minute: '2-digit',
          hour12: false
        }) + ' IST';
      }
      return String(rawTs);
    }
    return mondayData?.picks?.length ? 'Mon 08:00 IST' : null;
  })();
  const runModeLabel = mondayData?.run_mode || 'Auto';

  return (
    <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-3.5 sm:p-4 mb-4">
      {/* Compact Header bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#1b2336]">
        <div className="flex items-center gap-2 flex-wrap min-w-0">
          <Calendar className="w-4 h-4 text-blue-400 shrink-0" />
          <h2 className="text-sm sm:text-base font-bold text-white tracking-tight">
            Monday 08:00 AM Master Watchlist
          </h2>
          <span className="text-[11px] font-mono bg-blue-500/15 text-blue-300 border border-blue-500/30 px-2 py-0.5 rounded-full font-semibold">
            Top 15
          </span>
          {generatedLabel && (
            <span className="text-[11px] font-mono bg-[#121724] border border-[#1d2638] text-gray-400 px-2 py-0.5 rounded-full">
              Last run: {generatedLabel} · {runModeLabel}
            </span>
          )}
          {topSectors.length > 0 && (
            <span className="hidden lg:inline-flex items-center gap-1.5 text-[11px] text-gray-400 pl-2 border-l border-[#1d2638]">
              <span className="font-medium">Leaders:</span>
              <span className="text-emerald-400 font-medium">{topSectors.join(' • ')}</span>
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleToggleTrackRecord}
            className={`p91-interactive flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium cursor-pointer ${
              showTrackRecord
                ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300 font-semibold'
                : 'bg-[#161d2d] hover:bg-[#20293d] border-[#232d42] text-gray-200'
            }`}
          >
            <Trophy className="w-3.5 h-3.5 text-amber-400" />
            <span>Track Record</span>
          </button>

          {sectorSplitData.length > 0 && (
            <button
              type="button"
              onClick={() => setShowSectorSplit((v) => !v)}
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition-colors cursor-pointer ${
                showSectorSplit
                  ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300 font-semibold'
                  : 'bg-[#161d2d] hover:bg-[#20293d] border-[#232d42] text-gray-200'
              }`}
            >
              <PieChartIcon className="w-3.5 h-3.5 text-blue-400" />
              <span>Sector Split</span>
            </button>
          )}

          <button
            type="button"
            onClick={onRefreshMonday}
            disabled={isRefreshing}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 transition-colors disabled:opacity-50 cursor-pointer shrink-0"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin text-emerald-400' : ''}`} />
            <span>{isRefreshing ? 'Scanning...' : 'Re-run Scan'}</span>
          </button>
        </div>
      </div>

      <p className="mt-2 text-[11px] text-gray-400">
        Note: Weekly cached snapshot — table LTP may differ slightly from live price. Click any stock row for live price &amp; chart.
      </p>

      {/* Collapsible Monday Top 15 Track Record vs NIFTY 50 */}
      {showTrackRecord && (
        <div className="mt-3 bg-[#0f1422] border border-[#1b2336] rounded-lg p-3.5 text-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Trophy className="w-4 h-4 text-amber-400" />
              <span className="font-bold text-white">Monday Top 15 Benchmark Track Record (vs NIFTY 50)</span>
              <InfoTooltip
                side="bottom"
                text="Measures equal-weighted return of the 15 picks from Monday snapshot entry vs NIFTY 50 over the same period. Alpha = Top 15 % − NIFTY % (positive = beating the market). Winners = stocks currently in profit."
              />
            </div>
            {trackRecord?.avg_weekly_alpha_pct != null && (
              <span className={`px-2.5 py-0.5 rounded font-mono text-[11px] font-bold ${
                trackRecord.avg_weekly_alpha_pct >= 0
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                  : 'bg-red-500/15 text-red-400 border border-red-500/30'
              }`}>
                Avg Alpha: {trackRecord.avg_weekly_alpha_pct >= 0 ? '+' : ''}{trackRecord.avg_weekly_alpha_pct}%
              </span>
            )}
          </div>

          <p className="text-[11px] text-gray-400">
            Equal-weighted return from Monday snapshot entry vs NIFTY 50 · <span className="text-gray-300 font-medium">Alpha</span> = Top 15 % − NIFTY % · <span className="text-gray-300 font-medium">Winners</span> = picks in profit
          </p>

          {isLoadingTrack ? (
            <div className="py-4 flex items-center gap-2 text-gray-400 font-mono">
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-emerald-400" />
              <span>Evaluating weekly snapshots vs NIFTY 50...</span>
            </div>
          ) : !trackRecord?.weeks?.length ? (
            <p className="text-gray-400 font-mono text-[11px] py-2">
              First weekly benchmark snapshot recorded today — returns vs NIFTY 50 will accumulate automatically each trading week.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {trackRecord.weeks.map((wk) => (
                <div key={wk.scan_date} className="bg-[#090d16] border border-[#192236] rounded-lg p-3 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-white">{wk.week_label}</span>
                    <span className={`font-mono font-bold text-[11px] ${wk.alpha_pct >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                      Alpha {wk.alpha_pct >= 0 ? '+' : ''}{wk.alpha_pct}%
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[11px] font-mono text-gray-400">
                    <span>Top 15: <strong className={wk.basket_return_pct >= 0 ? 'text-emerald-400' : 'text-red-400'}>{wk.basket_return_pct >= 0 ? '+' : ''}{wk.basket_return_pct}%</strong></span>
                    <span>NIFTY: <strong className="text-gray-200">{wk.nifty_return_pct >= 0 ? '+' : ''}{wk.nifty_return_pct}%</strong></span>
                    <span>Winners: <strong className="text-white">{wk.winners_count}/{wk.total_picks}</strong></span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Collapsible Recharts Sector Split Panel */}
      {showSectorSplit && sectorSplitData.length > 0 && (
        <div className="mt-3 bg-[#0f1422] border border-[#1b2336] rounded-lg p-3 text-xs">
          <div className="flex items-center justify-between mb-2">
            <span className="font-semibold text-white">Top {allPicks.length} Sector Distribution</span>
            <span className="text-[10px] font-mono text-gray-400">{sectorSplitData.length} Sectors</span>
          </div>
          <div className="w-full" style={{ height: Math.max(96, sectorSplitData.length * 24) }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={sectorSplitData} layout="vertical" margin={{ top: 2, right: 64, left: 6, bottom: 2 }}>
                <XAxis type="number" hide />
                <YAxis
                  type="category"
                  dataKey="sector"
                  width={168}
                  tick={{ fill: '#64748b', fontSize: 11, fontWeight: 600 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(59, 130, 246, 0.08)' }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const d = payload[0].payload;
                    return (
                      <div className="bg-[#0c101a] border border-[#232d42] rounded-lg px-2.5 py-1.5 text-[11px] font-mono shadow-lg">
                        <div className="font-bold text-white">{d.sector}</div>
                        <div className="text-blue-400">
                          {d.count} picks ({d.pct}%)
                        </div>
                      </div>
                    );
                  }}
                />
                <Bar dataKey="count" radius={[0, 5, 5, 0]} barSize={11} background={{ fill: 'rgba(148, 163, 184, 0.16)', radius: 5 }}>
                  {sectorSplitData.map((entry, idx) => (
                    <Cell key={`sec-${idx}`} fill={entry.color} />
                  ))}
                  <LabelList
                    dataKey="label"
                    content={({ x, y, width, height, value }) => (
                      <text
                        x={(x || 0) + (width || 0) + 8}
                        y={(y || 0) + (height || 0) / 2 + 3.5}
                        fill="#64748b"
                        fontSize={10.5}
                        fontFamily="JetBrains Mono, monospace"
                        fontWeight={600}
                      >
                        {value}
                      </text>
                    )}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Top 15 Table */}
      <ScannerTable
        stocks={picks}
        selectedSymbol={selectedSymbol}
        onSelectStock={onSelectStock}
        onBuyStock={onOpenOrder}
        watchlistSymbols={watchlistSymbols}
        onToggleWatchlist={onToggleWatchlist}
        emptyMessage={
          searchQuery?.trim()
            ? `No stocks matching "${searchQuery}" found in Monday Top 15.`
            : 'No Monday Top 15 setups loaded yet.'
        }
        useWeeklyRank={true}
        isSandbox={isSandbox}
        isMarketOpen={isMarketOpen}
      />
    </div>
  );
}
