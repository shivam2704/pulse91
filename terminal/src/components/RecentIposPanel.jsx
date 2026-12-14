import React, { useState } from 'react';
import { Rocket, RefreshCw, Calendar, Flame, Sparkles } from 'lucide-react';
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
  watchlistSymbols = [],
  onToggleWatchlist = null
}) {
  const [ipoAnalyses, setIpoAnalyses] = useState({});
  const [analyzingKey, setAnalyzingKey] = useState(null);
  const [boardFilter, setBoardFilter] = useState('ALL'); // 'ALL' | 'Mainboard' | 'SME'

  const handleAnalyzeOpenIpo = async (item) => {
    const key = item.symbol || item.company_name;
    if (ipoAnalyses[key]) {
      setIpoAnalyses((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      return;
    }
    setAnalyzingKey(key);
    try {
      const res = await api.scan.analyzeOpenIpo({
        symbol: item.symbol || null,
        company_name: item.company_name
      });
      if (res && res.verdict) {
        setIpoAnalyses((prev) => ({ ...prev, [key]: res }));
      }
    } catch (e) {
      setIpoAnalyses((prev) => ({
        ...prev,
        [key]: { error: e.message || 'Analysis unavailable right now.' }
      }));
    } finally {
      setAnalyzingKey(null);
    }
  };

  const rankings = ipoData?.rankings || [];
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
  const filteredOpen = filterByQuery(liveIpos.open);
  const filteredUpcoming = filterByQuery(liveIpos.upcoming);

  const windows = [
    { days: 30, label: '30D' },
    { days: 90, label: '90D' },
    { days: 180, label: '6M' },
    { days: 365, label: '1Y' }
  ];

  const handleActiveRefresh = () => {
    if (ipoSubTab === 'LISTED') {
      onRefresh();
    } else {
      onRefreshLive();
    }
  };

  const activeBusy = ipoSubTab === 'LISTED' ? isLoading : isLoadingLive;

  return (
    <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-4 sm:p-5 shadow-xl">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pb-4 border-b border-[#1b2336]">
        <div className="flex items-start gap-3">
          <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 shrink-0">
            <Rocket className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base sm:text-lg font-bold text-white tracking-tight flex items-center gap-2 flex-wrap">
              <span>NSE IPO Tracker</span>
              <InfoTooltip text="Listed (1Y) scores newly listed equities via 5-Pillar Confluence. Open Now & Upcoming pull live NSE primary-market schedules & subscription." />
              {ipoSubTab === 'LISTED' && ipoData?.total_listed_in_window != null && (
                <span className="text-[11px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2.5 py-0.5 rounded-full">
                  {ipoData.total_listed_in_window} Listed • {ipoData.returned_count} Strong (≥65)
                </span>
              )}
            </h2>
            <p className="text-xs text-gray-400 mt-0.5">
              {ipoSubTab === 'LISTED'
                ? 'Listed IPOs (score ≥ 65) ranked by 5-Pillar Confluence & VCP Base Engine'
                : ipoSubTab === 'OPEN'
                ? 'Currently open NSE IPOs with live subscription & price band'
                : 'Upcoming NSE IPOs scheduled to open'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          {/* Sub-Tabs: Listed (1Y) | Open Now | Upcoming */}
          <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold">
            {[
              { key: 'LISTED', label: `Listed (${rankings.length})` },
              { key: 'OPEN', label: `Open Now (${liveIpos.open.length})` },
              { key: 'UPCOMING', label: `Upcoming (${liveIpos.upcoming.length})` }
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => onChangeSubTab(tab.key)}
                className={`p91-interactive px-2.5 py-1 rounded-md border whitespace-nowrap cursor-pointer ${
                  ipoSubTab === tab.key
                    ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40'
                    : 'border-transparent text-gray-400 hover:text-white'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {ipoSubTab === 'LISTED' && (
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-mono font-semibold">
              {windows.map((w) => (
                <button
                  key={w.days}
                  type="button"
                  onClick={() => onChangeDays(w.days)}
                  className={`p91-interactive px-2 py-1 rounded-md border cursor-pointer ${
                    ipoDays === w.days
                      ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40'
                      : 'border-transparent text-gray-400 hover:text-white'
                  }`}
                >
                  {w.label}
                </button>
              ))}
            </div>
          )}

          {ipoSubTab !== 'LISTED' && (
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
                  className={`p91-interactive px-2.5 py-1 rounded-md border cursor-pointer ${
                    boardFilter === b.key
                      ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40'
                      : 'border-transparent text-gray-400 hover:text-white'
                  }`}
                >
                  {b.label}
                </button>
              ))}
            </div>
          )}

          <button
            type="button"
            onClick={handleActiveRefresh}
            disabled={activeBusy}
            className="p91-interactive flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 cursor-pointer disabled:cursor-wait whitespace-nowrap"
          >
            <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${activeBusy ? 'animate-spin text-emerald-400' : ''}`} />
            <span>Re-run Scan</span>
          </button>
        </div>
      </div>

      {ipoSubTab === 'LISTED' && (
        isLoading && rankings.length === 0 ? (
          <div className="py-12 flex flex-col items-center justify-center gap-3 text-gray-400">
            <RefreshCw className="w-6 h-6 animate-spin text-emerald-400" />
            <span className="text-xs font-mono">Fetching recent NSE IPOs &amp; computing 5-Pillar Confluence...</span>
          </div>
        ) : (
          <ScannerTable
            stocks={filteredListed}
            selectedSymbol={selectedSymbol}
            onSelectStock={onSelectStock}
            onBuyStock={onBuyStock}
            watchlistSymbols={watchlistSymbols}
            onToggleWatchlist={onToggleWatchlist}
            emptyMessage={
              searchQuery
                ? `No recent IPOs matching "${searchQuery}" found.`
                : 'No strong-contender IPOs found for this window.'
            }
          />
        )
      )}

      {ipoSubTab !== 'LISTED' && (() => {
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
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 mt-4 items-start">
            {rows.map((item) => (
              <div
                key={`${item.symbol || item.company_name}-${item.start_date}`}
                className="bg-[#0f1422] border border-[#1b2336] rounded-xl p-4 flex flex-col gap-3"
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

                <div className="grid grid-cols-2 gap-2 pt-2.5 border-t border-[#161d2d] text-xs">
                  <div>
                    <span className="text-[10px] text-gray-500 block">Price Band</span>
                    <span className="font-mono font-bold text-white">{item.price_band}</span>
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] text-gray-500 block">Offer Dates</span>
                    <span className="font-mono text-gray-300 inline-flex items-center gap-1">
                      <Calendar className="w-3 h-3 text-gray-500" />
                      {item.start_date} – {item.end_date}
                    </span>
                  </div>
                </div>

                <div className="text-[10px] text-gray-400 font-mono flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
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

                {ipoSubTab === 'OPEN' && (item.qib_x != null || item.nii_x != null || item.retail_x != null) && (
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
                    <div className="pt-1 space-y-2">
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
                            <span>{analysis ? 'Hide IPO Analysis' : 'Analyze IPO'}</span>
                          </>
                        )}
                      </button>

                      {analysis && (
                        <div className="bg-[#090d16] border border-[#1a2438] rounded-lg p-3 space-y-1.5 text-xs">
                          {analysis.error ? (
                            <p className="text-red-400 font-mono text-[11px]">{analysis.error}</p>
                          ) : (
                            <>
                              <div className="flex items-center justify-between gap-2">
                                <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase ${
                                  analysis.verdict?.includes('STRONG')
                                    ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                                    : analysis.verdict?.includes('AVOID')
                                    ? 'bg-red-500/15 text-red-400 border border-red-500/30'
                                    : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                                }`}>
                                  {analysis.verdict}
                                </span>
                                {analysis.provider && (
                                  <span className="text-[10px] font-mono text-gray-500 truncate">{analysis.provider}</span>
                                )}
                              </div>
                              {analysis.financials_summary && (
                                <p className="text-gray-300 leading-relaxed"><strong className="text-purple-400">Financials:</strong> {analysis.financials_summary}</p>
                              )}
                              <p className="text-gray-300 leading-relaxed"><strong className="text-emerald-400">Demand:</strong> {analysis.demand_signal}</p>
                              <p className="text-gray-300 leading-relaxed"><strong className="text-amber-400">Risk:</strong> {analysis.key_risk}</p>
                              <p className="text-gray-200 leading-relaxed"><strong className="text-blue-400">Takeaway:</strong> {analysis.takeaway}</p>
                              {Array.isArray(analysis.sources) && analysis.sources.length > 0 && (
                                <div className="pt-1 flex items-center gap-1.5 flex-wrap">
                                  <span className="text-[10px] font-mono text-gray-500">Sources:</span>
                                  {analysis.sources.map((src, idx) => (
                                    <a
                                      key={idx}
                                      href={src.url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="text-[10px] font-mono text-emerald-400 hover:underline bg-[#0f1626] border border-[#1d2942] px-1.5 py-0.5 rounded truncate max-w-[160px]"
                                    >
                                      {src.title || 'Source'}
                                    </a>
                                  ))}
                                </div>
                              )}
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            ))}
          </div>
        );
      })()}
    </div>
  );
}
