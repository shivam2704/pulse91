import React, { useState, useEffect } from 'react';
import { Rocket, RefreshCw, Calendar, Flame, Sparkles, X } from 'lucide-react';
import ScannerTable from './ScannerTable';
import InfoTooltip from './InfoTooltip';
import { api } from '../services/api';

export default function RecentIposPanel({
  ipoData,
  ipoDays,
  isLoading,
  liveIpos,
  isLoadingLive,
  ipoSubTab,
  onChangeSubTab,
  searchQuery,
  selectedSymbol,
  onChangeDays,
  onRefresh,
  onRefreshLive,
  onSelectStock,
  onBuyStock,
  isSandbox = true,
  isMarketOpen = true,
  watchlistSymbols = [],
  onToggleWatchlist = null
}) {
  const [ipoAnalyses, setIpoAnalyses] = useState({});
  const [analyzingKey, setAnalyzingKey] = useState(null);
  const [activeAnalysisKey, setActiveAnalysisKey] = useState(null);
  const [boardFilter, setBoardFilter] = useState('ALL'); // 'ALL' | 'Mainboard' | 'SME'

  useEffect(() => {
    if (!activeAnalysisKey) return;
    const onKey = (e) => {
      if (e.key === 'Escape') setActiveAnalysisKey(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeAnalysisKey]);

  const handleAnalyzeOpenIpo = async (item) => {
    const key = item.symbol || item.company_name;
    if (ipoAnalyses[key]) {
      setActiveAnalysisKey(key);
      return;
    }
    setAnalyzingKey(key);
    try {
      const res = await api.scan.analyzeOpenIpo({
        symbol: item.symbol || null,
        company_name: item.company_name
      });
      if (res && res.verdict) {
        setIpoAnalyses((prev) => ({ ...prev, [key]: { ...res, _item: item } }));
        setActiveAnalysisKey(key);
      } else {
        setIpoAnalyses((prev) => ({ ...prev, [key]: { error: 'Analysis unavailable.', _item: item } }));
        setActiveAnalysisKey(key);
      }
    } catch (e) {
      setIpoAnalyses((prev) => ({ ...prev, [key]: { error: e?.message || 'Failed to analyze IPO.', _item: item } }));
      setActiveAnalysisKey(key);
    } finally {
      setAnalyzingKey(null);
    }
  };

  const rankings = ipoData?.rankings || [];
  const recent7d = ipoData?.recently_listed_7d || [];
  const q = (searchQuery || '').toLowerCase().trim();
  const filterByQuery = (list) =>
    !q
      ? list
      : list.filter(
          (item) =>
            item.symbol?.toLowerCase().includes(q) ||
            item.company_name?.toLowerCase().includes(q) ||
            item.sector?.toLowerCase().includes(q)
        );

  const filteredListed = filterByQuery(rankings);
  const filteredRecent7d = filterByQuery(recent7d);
  const filteredOpen = filterByQuery(liveIpos.open);
  const filteredUpcoming = filterByQuery(liveIpos.upcoming);

  const windows = [
    { days: 30, label: '30D' },
    { days: 90, label: '90D' },
    { days: 180, label: '6M' },
    { days: 365, label: '1Y' }
  ];

  const handleActiveRefresh = () => {
    if (ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D') {
      onRefresh();
    } else {
      onRefreshLive();
    }
  };

  const isBgRefreshing = Boolean(ipoData?.is_refreshing);
  const activeBusy = (ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D')
    ? (isLoading || isBgRefreshing)
    : isLoadingLive;

  return (
    <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-4 sm:p-5 shadow-xl">
      <div className="space-y-2.5 pb-3.5 border-b border-[#1b2336]">
        {/* Row 1: Title + Last run | Sub-tabs + Re-run Scan (never wraps/jumps) */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 shrink-0">
              <Rocket className="w-4 h-4" />
            </div>
            <h2 className="text-base sm:text-lg font-bold text-white tracking-tight">NSE IPO Tracker</h2>
            <InfoTooltip text="Listed (1Y) scores newly listed equities via 5-Pillar Confluence. Recently Listed (7D) shows all listings from the last 7 days unfiltered. Open Now & Upcoming pull live NSE primary-market schedules & subscription." />
            {(ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D' ? ipoData?.scanned_at : liveIpos?.fetched_at) && (
              <span className="text-[11px] font-mono bg-[#121724] border border-[#1d2638] text-gray-400 px-2 py-0.5 rounded-full">
                Last run: {ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D' ? ipoData.scanned_at : liveIpos.fetched_at} · {(ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D' ? ipoData?.run_mode : liveIpos?.run_mode) || 'Auto'}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* Sub-Tabs: Listed | Recently Listed (7D) | Open Now | Upcoming */}
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold tabular-nums">
              {[
                { key: 'LISTED', label: `Listed (${rankings.length})`, minW: 'min-w-[84px]' },
                { key: 'RECENT_7D', label: `Recently Listed (${recent7d.length})`, minW: 'min-w-[128px]' },
                { key: 'OPEN', label: `Open Now (${liveIpos.open.length})`, minW: 'min-w-[98px]' },
                { key: 'UPCOMING', label: `Upcoming (${liveIpos.upcoming.length})`, minW: 'min-w-[100px]' }
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => onChangeSubTab(tab.key)}
                  className={`p91-seg-btn ${tab.minW} text-center px-2.5 py-1 rounded-md leading-4 whitespace-nowrap cursor-pointer ${
                    ipoSubTab === tab.key
                      ? 'p91-seg-active'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={handleActiveRefresh}
              disabled={activeBusy}
              className="min-w-[118px] flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 transition-colors cursor-pointer disabled:cursor-wait whitespace-nowrap"
            >
              <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${activeBusy ? 'animate-spin text-blue-400' : ''}`} />
              <span>{activeBusy ? (isBgRefreshing && (ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D') ? 'Refreshing...' : 'Scanning...') : 'Re-run Scan'}</span>
            </button>
          </div>
        </div>

        {/* Row 2: Subtitle & Summary | Context Filters (fixed min-height prevents layout jump) */}
        <div className="flex flex-wrap items-center justify-between gap-2 min-h-[28px]">
          <div className="flex items-center gap-2 flex-wrap">
            <p className="text-xs text-gray-400">
              {ipoSubTab === 'LISTED'
                ? 'Listed IPOs (score ≥ 65) ranked by 5-Pillar Confluence & VCP Base Engine'
                : ipoSubTab === 'RECENT_7D'
                ? 'All NSE IPOs listed in the last 7 days (unfiltered)'
                : ipoSubTab === 'OPEN'
                ? 'Currently open NSE IPOs with live subscription & price band'
                : 'Upcoming NSE IPOs scheduled to open'}
            </p>
            {ipoSubTab === 'LISTED' && ipoData?.total_listed_in_window != null && (
              <span className="text-[11px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2.5 py-0.5 rounded-full">
                {ipoData.total_listed_in_window} Listed • {ipoData.returned_count} Strong (≥65)
              </span>
            )}
          </div>

          {ipoSubTab === 'LISTED' && (
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-mono font-semibold tabular-nums">
              {windows.map((w) => (
                <button
                  key={w.days}
                  type="button"
                  onClick={() => onChangeDays(w.days)}
                  className={`p91-seg-btn min-w-[38px] px-2 py-0.5 rounded-md leading-4 text-center whitespace-nowrap cursor-pointer ${
                    ipoDays === w.days
                      ? 'p91-seg-active'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {w.label}
                </button>
              ))}
            </div>
          )}

          {(ipoSubTab === 'OPEN' || ipoSubTab === 'UPCOMING') && (
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-mono font-semibold">
              {[
                { key: 'ALL', label: 'All' },
                { key: 'Mainboard', label: 'Mainboard' },
                { key: 'SME', label: 'SME' }
              ].map((b) => (
                <button
                  key={b.key}
                  type="button"
                  onClick={() => setBoardFilter(b.key)}
                  className={`p91-seg-btn px-2.5 py-0.5 rounded-md leading-4 whitespace-nowrap cursor-pointer ${
                    boardFilter === b.key
                      ? 'p91-seg-active'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {b.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {(ipoSubTab === 'LISTED' || ipoSubTab === 'RECENT_7D') && (
        isLoading && !ipoData ? (
          <div className="py-12 flex flex-col items-center justify-center gap-3 text-gray-400">
            <RefreshCw className="w-6 h-6 animate-spin text-emerald-400" />
            <span className="text-xs font-mono">
              {ipoSubTab === 'LISTED'
                ? 'Fetching recent NSE IPOs & computing 5-Pillar Confluence...'
                : 'Loading last 7 days NSE IPO listings...'}
            </span>
          </div>
        ) : (
          <div className="relative">
            {isBgRefreshing && (
              <div className="mt-3 mb-2 flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg bg-blue-500/10 border border-blue-500/25 text-xs font-mono text-blue-200">
                <div className="flex items-center gap-2.5">
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-400 shrink-0" />
                  <span>
                    Refreshing IPO scan in the background — results will update automatically once complete.
                  </span>
                </div>
                {ipoData?.refresh_started_at && (
                  <span className="text-[10px] text-blue-300/80 whitespace-nowrap hidden sm:inline">
                    Started {ipoData.refresh_started_at}
                  </span>
                )}
              </div>
            )}
            {isLoading && (
              <div className="p91-loading-scrim absolute inset-0 z-30 flex items-start justify-center pt-16 backdrop-blur-[1px] rounded-lg pointer-events-auto">
                <div className="flex items-center gap-2 px-3.5 py-2 rounded-full bg-[#131a29] border border-[#20293d] shadow-lg text-xs font-mono text-gray-200">
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-400" />
                  <span>
                    {ipoSubTab === 'LISTED'
                      ? `Loading ${ipoDays}D IPO window...`
                      : 'Loading last 7 days listings...'}
                  </span>
                </div>
              </div>
            )}
            <div className={isLoading ? 'opacity-55 transition-opacity duration-150' : 'transition-opacity duration-150'}>
              {isBgRefreshing && ipoSubTab === 'LISTED' && filteredListed.length === 0 ? (
                <div className="py-12 flex flex-col items-center justify-center gap-3 text-gray-400">
                  <RefreshCw className="w-6 h-6 animate-spin text-blue-400" />
                  <span className="text-xs font-mono text-center max-w-md">
                    Running weekly IPO scan in the background — results will appear automatically once ready.
                  </span>
                </div>
              ) : (
                <ScannerTable
                stocks={ipoSubTab === 'LISTED' ? filteredListed : filteredRecent7d}
                selectedSymbol={selectedSymbol}
                onSelectStock={onSelectStock}
                onBuyStock={onBuyStock}
                alwaysShowVerdict={true}
                isSandbox={isSandbox}
                isMarketOpen={isMarketOpen}
                watchlistSymbols={watchlistSymbols}
                onToggleWatchlist={onToggleWatchlist}
                emptyMessage={
                  ipoSubTab === 'LISTED'
                    ? (searchQuery ? `No recent IPOs matching "${searchQuery}" found.` : 'No strong-contender IPOs found for this window.')
                    : (searchQuery ? `No recently listed IPOs matching "${searchQuery}" found.` : 'No NSE IPOs listed in the last 7 days.')
                }
              />
              )}
            </div>
          </div>
        )
      )}

      {(ipoSubTab === 'OPEN' || ipoSubTab === 'UPCOMING') && (() => {
        const baseRows = ipoSubTab === 'OPEN' ? filteredOpen : filteredUpcoming;
        const rows = boardFilter === 'ALL' ? baseRows : baseRows.filter((r) => r.board === boardFilter);
        if (isLoadingLive && rows.length === 0) {
          return (
            <div className="py-12 flex flex-col items-center justify-center gap-3 text-gray-400">
              <RefreshCw className="w-6 h-6 animate-spin text-emerald-400" />
              <span className="text-xs font-mono">Fetching live NSE IPO schedule...</span>
            </div>
          );
        }
        if (rows.length === 0) {
          return (
            <div className="py-10 text-center text-xs text-gray-400 font-mono">
              {!liveIpos.source_available
                ? 'Live NSE IPO feed temporarily unavailable. Click Re-run Scan to retry.'
                : ipoSubTab === 'OPEN'
                ? 'No IPOs currently open for subscription on NSE.'
                : 'No upcoming IPOs scheduled on NSE right now.'}
            </div>
          );
        }
        return (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 mt-4 items-stretch">
            {rows.map((item) => (
              <div
                key={`${item.symbol || item.company_name}-${item.start_date}`}
                className="bg-[#0f1422] border border-[#1b2336] rounded-xl p-4 flex flex-col gap-3 h-full"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-bold text-sm text-white truncate">{item.company_name}</div>
                    <div className="flex items-center gap-2 mt-1 text-[11px] font-mono">
                      {item.symbol && <span className="text-emerald-400 font-bold">{item.symbol}</span>}
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                        item.board === 'SME'
                          ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                          : 'bg-blue-500/15 text-blue-300 border border-blue-500/30'
                      }`}>
                        {item.board}
                      </span>
                    </div>
                  </div>
                  {ipoSubTab === 'OPEN' && item.subscription_x != null && (
                    <span className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-mono text-[11px] font-bold shrink-0 border ${
                      item.subscription_x >= 3
                        ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                        : item.subscription_x >= 1
                        ? 'bg-amber-500/15 border-amber-500/30 text-amber-300'
                        : 'bg-red-500/15 border-red-500/30 text-red-300'
                    }`}>
                      <Flame className="w-3 h-3" />
                      {item.subscription_x}x
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2.5 border-t border-[#161d2d] text-xs">
                  <div>
                    <span className="text-[10px] text-gray-500 block">Price Band</span>
                    <span className="font-mono font-bold text-white">{item.price_band}</span>
                  </div>
                  <div className="sm:text-right">
                    <span className="text-[10px] text-gray-500 block">Offer Dates</span>
                    <span className="font-mono text-gray-300 inline-flex items-center gap-1">
                      <Calendar className="w-3 h-3 text-gray-500 shrink-0" />
                      {item.start_date} – {item.end_date}
                    </span>
                  </div>
                </div>

                <div className="text-[10px] text-gray-400 font-mono flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <span>{item.issue_type}</span>
                    {ipoSubTab === 'OPEN' && item.demand_verdict && (
                      <span className={`px-2 py-0.5 rounded font-semibold uppercase ${
                        item.demand_verdict.includes('STRONG') || item.demand_verdict.includes('HIGH')
                          ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                          : item.demand_verdict.includes('HEALTHY')
                          ? 'bg-blue-500/15 text-blue-300 border border-blue-500/30'
                          : item.demand_verdict.includes('LOW')
                          ? 'bg-red-500/15 text-red-300 border border-red-500/30'
                          : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                      }`}>
                        {item.demand_verdict}
                      </span>
                    )}
                  </div>
                  {item.status && <span className="text-emerald-400 shrink-0">{item.status}</span>}
                </div>

                {ipoSubTab === 'OPEN' && (
                  <div className="grid grid-cols-3 gap-1.5 text-[10px] font-mono bg-[#0b0f19] border border-[#172033] rounded-lg p-2">
                    <div>
                      <span className="text-gray-500 block">QIB</span>
                      <span className="text-white font-bold">{item.qib_x != null ? `${item.qib_x}x` : '—'}</span>
                    </div>
                    <div>
                      <span className="text-gray-500 block">NII / HNI</span>
                      <span className="text-white font-bold">{item.nii_x != null ? `${item.nii_x}x` : '—'}</span>
                    </div>
                    <div>
                      <span className="text-gray-500 block">Retail</span>
                      <span className="text-white font-bold">{item.retail_x != null ? `${item.retail_x}x` : '—'}</span>
                    </div>
                  </div>
                )}

                {ipoSubTab === 'OPEN' && (() => {
                  const key = item.symbol || item.company_name;
                  const analysis = ipoAnalyses[key];
                  const isBusy = analyzingKey === key;
                  return (
                    <div className="mt-auto pt-1">
                      <button
                        type="button"
                        onClick={() => handleAnalyzeOpenIpo(item)}
                        disabled={isBusy}
                        className="p91-interactive w-full py-1.5 px-3 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-60"
                      >
                        {isBusy ? (
                          <>
                            <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                            <span>Analyzing Demand &amp; Risk...</span>
                          </>
                        ) : (
                          <>
                            <Sparkles className="w-3.5 h-3.5" />
                            <span>{analysis ? 'View IPO Analysis' : 'Analyze IPO'}</span>
                          </>
                        )}
                      </button>
                    </div>
                  );
                })()}
              </div>
            ))}
          </div>
        );
      })()}

      {/* Clean Modal for Open IPO AI Analysis (keeps 3-col grid uniform) */}
      {activeAnalysisKey && ipoAnalyses[activeAnalysisKey] && (() => {
        const analysis = ipoAnalyses[activeAnalysisKey];
        const item = analysis._item || {};
        return (
          <div
            className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto overscroll-contain"
            onClick={() => setActiveAnalysisKey(null)}
          >
            <div
              className="relative w-full max-w-xl bg-[#0d131f] border border-[#1e293b] rounded-2xl shadow-2xl overflow-hidden my-auto"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="px-5 py-4 border-b border-[#1b2336] bg-[#090d16] flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Sparkles className="w-4 h-4 text-emerald-400 shrink-0" />
                    <h3 className="text-base font-bold text-white truncate">{item.company_name || activeAnalysisKey}</h3>
                    {item.symbol && <span className="text-xs font-mono text-emerald-400 font-bold">{item.symbol}</span>}
                  </div>
                  <p className="text-xs text-gray-400 mt-0.5 font-mono">
                    {item.price_band ? `${item.price_band} · ` : ''}
                    {item.subscription_x != null ? `Sub: ${item.subscription_x}x` : 'Open NSE IPO'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setActiveAnalysisKey(null)}
                  className="p-1.5 rounded-lg text-gray-400 hover:text-white bg-[#141a29] hover:bg-[#1e273d] border border-[#222b40] cursor-pointer shrink-0"
                  title="Close (Esc)"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="p-5 space-y-3 text-xs">
                {analysis.error ? (
                  <p className="text-red-400 font-mono text-xs">{analysis.error}</p>
                ) : (
                  <>
                    <div className="flex items-center justify-between gap-2">
                      <span className={`px-2.5 py-1 rounded text-[11px] font-mono font-bold uppercase ${
                        analysis.verdict?.includes('STRONG')
                          ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                          : analysis.verdict?.includes('AVOID')
                          ? 'bg-red-500/15 text-red-400 border border-red-500/30'
                          : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                      }`}>
                        {analysis.verdict}
                      </span>
                      {analysis.provider && (
                        <span className="text-[11px] font-mono text-gray-400">{analysis.provider}</span>
                      )}
                    </div>
                    {analysis.financials_summary && (
                      <p className="text-gray-300 leading-relaxed"><strong className="text-purple-400">Financials:</strong> {analysis.financials_summary}</p>
                    )}
                    <p className="text-gray-300 leading-relaxed"><strong className="text-emerald-400">Demand:</strong> {analysis.demand_signal}</p>
                    <p className="text-gray-300 leading-relaxed"><strong className="text-amber-400">Risk:</strong> {analysis.key_risk}</p>
                    <p className="text-gray-200 leading-relaxed"><strong className="text-blue-400">Takeaway:</strong> {analysis.takeaway}</p>
                    {Array.isArray(analysis.sources) && analysis.sources.length > 0 && (
                      <div className="pt-2 border-t border-[#1b2336] flex items-center gap-1.5 flex-wrap">
                        <span className="text-[10px] font-mono text-gray-500">Sources:</span>
                        {analysis.sources.map((src, idx) => (
                          <a
                            key={idx}
                            href={src.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-[10px] font-mono text-emerald-400 hover:underline bg-[#0f1626] border border-[#1d2942] px-1.5 py-0.5 rounded truncate max-w-[200px]"
                          >
                            {src.title || 'Source'}
                          </a>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        );
      })()}
    </div>
  );
}
