import React from 'react';
import { Calendar, RefreshCw } from 'lucide-react';
import ScannerTable from './ScannerTable';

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
  isMarketOpen = true
}) {
  const allPicks = mondayData?.picks || [];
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
    const rawTs = mondayData?.generated_at || mondayData?.timestamp || mondayData?.scan_time;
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
              Generated {generatedLabel}
            </span>
          )}
          {topSectors.length > 0 && (
            <span className="hidden lg:inline-flex items-center gap-1.5 text-[11px] text-gray-400 pl-2 border-l border-[#1d2638]">
              <span className="font-medium">Leaders:</span>
              <span className="text-emerald-400 font-medium">{topSectors.join(' • ')}</span>
            </span>
          )}
        </div>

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

      {/* Top 15 Table */}
      <ScannerTable
        stocks={picks}
        selectedSymbol={selectedSymbol}
        onSelectStock={onSelectStock}
        onBuyStock={onOpenOrder}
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
