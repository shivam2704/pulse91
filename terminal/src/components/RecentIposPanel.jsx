import React from 'react';
import { Rocket, RefreshCw } from 'lucide-react';
import ScannerTable from './ScannerTable';
import InfoTooltip from './InfoTooltip';

export default function RecentIposPanel({
  ipoData,
  ipoDays,
  isLoading,
  searchQuery,
  selectedSymbol,
  onChangeDays,
  onRefresh,
  onSelectStock,
  onBuyStock
}) {
  const rankings = ipoData?.rankings || [];
  const filtered = rankings.filter((stock) => {
    if (!searchQuery?.trim()) return true;
    const q = searchQuery.toLowerCase().trim();
    return (
      stock.symbol?.toLowerCase().includes(q) ||
      stock.company_name?.toLowerCase().includes(q) ||
      stock.sector?.toLowerCase().includes(q)
    );
  });

  const windows = [
    { days: 30, label: '30D' },
    { days: 90, label: '90D' },
    { days: 180, label: '6M' },
    { days: 365, label: '1Y' }
  ];

  return (
    <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-4 sm:p-5 shadow-xl">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pb-4 border-b border-[#1b2336]">
        <div className="flex items-start gap-3">
          <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 shrink-0">
            <Rocket className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base sm:text-lg font-bold text-white tracking-tight flex items-center gap-2 flex-wrap">
              <span>Recent NSE IPOs (Last {ipoDays === 365 ? '1 Year' : `${ipoDays} Days`})</span>
              <InfoTooltip text="Tracks newly listed NSE Mainboard (EQ) equities up to 1 year from listing date and ranks them by 5-Pillar Confluence + Minervini IPO Base setup." />
              {ipoData?.total_listed_in_window != null && (
                <span className="text-[11px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2.5 py-0.5 rounded-full">
                  {ipoData.total_listed_in_window} Listed • Top {ipoData.returned_count} Scored
                </span>
              )}
            </h2>
            <p className="text-xs text-gray-400 mt-0.5">
              Official NSE listing feed scored via 5-Pillar Confluence &amp; VCP Base Engine
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-mono font-semibold">
            {windows.map((w) => (
              <button
                key={w.days}
                type="button"
                onClick={() => onChangeDays(w.days)}
                className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                  ipoDays === w.days
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                    : 'text-gray-400 hover:text-white'
                }`}
              >
                {w.label}
              </button>
            ))}
          </div>

          {ipoData?.summary && (
            <div className="bg-[#121724] border border-[#1b2336] px-3 py-1.5 rounded-lg text-[11px] font-mono flex items-center gap-2.5">
              <span>
                Strong Buy <strong className="text-emerald-400">{ipoData.summary.strong_buy_count}</strong>
              </span>
              <span className="text-gray-600">•</span>
              <span>
                Momentum <strong className="text-blue-400">{ipoData.summary.momentum_buy_count}</strong>
              </span>
              <span className="text-gray-600">•</span>
              <span>
                Avg <strong className="text-white">{ipoData.summary.average_confluence_score}</strong>
              </span>
            </div>
          )}

          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-emerald-400' : ''}`} />
            <span>{isLoading ? 'Scanning...' : 'Re-run Scan'}</span>
          </button>
        </div>
      </div>

      {isLoading && rankings.length === 0 ? (
        <div className="py-12 flex flex-col items-center justify-center gap-3 text-gray-400">
          <RefreshCw className="w-6 h-6 animate-spin text-emerald-400" />
          <span className="text-xs font-mono">Fetching recent NSE IPOs &amp; computing 5-Pillar Confluence...</span>
        </div>
      ) : (
        <ScannerTable
          stocks={filtered}
          selectedSymbol={selectedSymbol}
          onSelectStock={onSelectStock}
          onBuyStock={onBuyStock}
          emptyMessage={
            searchQuery
              ? `No recent IPOs matching "${searchQuery}" found.`
              : 'No recent NSE IPO listings found for this window.'
          }
        />
      )}
    </div>
  );
}
