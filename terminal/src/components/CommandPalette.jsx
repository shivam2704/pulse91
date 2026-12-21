import React, { useState, useEffect } from 'react';
import { Command } from 'cmdk';
import { apiUrl } from '../services/api';
import {
  Search,
  TrendingUp,
  Layers,
  Calendar,
  Zap,
  Briefcase,
  Rocket,
  BarChart2,
  Wallet,
  Sparkles,
  Sun,
  Moon,
  Loader2,
  ArrowRight,
  X,
} from 'lucide-react';
import { formatINR } from '../utils/formatters';

const ALL_INDICES = [
  { key: 'NIFTY_50', label: 'Nifty 50' },
  { key: 'NIFTY_NEXT_50', label: 'Next 50' },
  { key: 'NIFTY_MIDCAP_100', label: 'Midcap 100' },
  { key: 'NIFTY_SMALLCAP_100', label: 'Smallcap 100' },
  { key: 'NIFTY_BANK', label: 'Bank Nifty' },
  { key: 'NIFTY_AUTO', label: 'Nifty Auto' },
  { key: 'NIFTY_IT', label: 'Nifty IT' },
  { key: 'NIFTY_PHARMA', label: 'Nifty Pharma' },
  { key: 'NIFTY_METAL', label: 'Nifty Metal' },
  { key: 'NIFTY_FMCG', label: 'Nifty FMCG' },
];

export default function CommandPalette({
  isOpen,
  onClose,
  mondayPicks = [],
  onSelectStock,
  onSelectIndex,
  onSelectTab,
  onOpenNiftyChart,
  onOpenDemat,
  onToggleBrief,
  onToggleTheme,
  theme = 'dark',
}) {
  const [query, setQuery] = useState('');
  const [remoteResults, setRemoteResults] = useState({ indices: [], stocks: [] });
  const [isSearching, setIsSearching] = useState(false);

  useEffect(() => {
    if (!isOpen) {
      setQuery('');
      setRemoteResults({ indices: [], stocks: [] });
      return;
    }
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    const q = query.trim();
    if (!isOpen || !q) {
      setRemoteResults({ indices: [], stocks: [] });
      setIsSearching(false);
      return;
    }
    const controller = new AbortController();
    let cancelled = false;
    const timer = setTimeout(async () => {
      setIsSearching(true);
      try {
        const res = await fetch(apiUrl(`/api/v1/scan/search?q=${encodeURIComponent(q)}`), {
          signal: controller.signal,
        });
        if (!cancelled && res.ok) {
          const data = await res.json();
          if (!cancelled) {
            setRemoteResults({
              indices: data.indices || [],
              stocks: data.stocks || [],
            });
          }
        }
      } catch (err) {
        if (err?.name !== 'AbortError') {
          // Non-fatal
        }
      } finally {
        if (!cancelled) setIsSearching(false);
      }
    }, 150);
    return () => {
      cancelled = true;
      controller.abort();
      clearTimeout(timer);
    };
  }, [query, isOpen]);

  if (!isOpen) return null;

  const runAndClose = (fn) => {
    onClose();
    fn?.();
  };

  const topPicks = mondayPicks.slice(0, 5);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-start justify-center pt-[10vh] p-3 sm:p-5 overscroll-contain"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl bg-[#0c101a] border border-[#20293d] rounded-2xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <Command label="Pulse91 Command Palette" shouldFilter={!query.trim()}>
          {/* Search Input Header */}
          <div className="flex items-center gap-2.5 px-3.5 py-2.5 border-b border-[#1b2336]">
            <Search className="w-4 h-4 text-gray-400 shrink-0" />
            <Command.Input
              autoFocus
              value={query}
              onValueChange={setQuery}
              placeholder="Jump to ticker (HAL, TCS), index, tab, or action..."
              className="w-full bg-transparent text-xs sm:text-sm text-white placeholder-gray-500 focus:outline-none border-none shadow-none"
            />
            {isSearching && <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-400 shrink-0" />}
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-md text-gray-400 hover:text-white cursor-pointer"
              title="Close (Esc)"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <Command.List className="max-h-[60vh] overflow-y-auto p-2 space-y-2 text-xs">
            <Command.Empty className="py-8 text-center text-gray-400 text-xs">
              {isSearching ? 'Searching NSE universe...' : 'No matching stocks, indices, or commands.'}
            </Command.Empty>

            {/* Remote Search Results when query is non-empty */}
            {query.trim() && remoteResults.stocks.length > 0 && (
              <Command.Group heading="NSE Constituent Stocks" className="p91-cmdk-group">
                {remoteResults.stocks.map((stock) => (
                  <Command.Item
                    key={`stock-${stock.symbol}`}
                    value={`stock ${stock.symbol} ${stock.name}`}
                    onSelect={() => runAndClose(() => onSelectStock?.(stock.symbol))}
                    className="p91-cmdk-item flex items-center justify-between px-2.5 py-2 rounded-lg cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <TrendingUp className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                      <span className="font-mono font-bold text-white shrink-0">{stock.symbol}</span>
                      <span className="text-gray-400 truncate">{stock.name}</span>
                    </div>
                    <span className="text-[10px] font-mono text-gray-400 flex items-center gap-1 shrink-0">
                      Chart & Thesis <ArrowRight className="w-3 h-3" />
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            {query.trim() && remoteResults.indices.length > 0 && (
              <Command.Group heading="NSE Indices" className="p91-cmdk-group">
                {remoteResults.indices.map((idx) => (
                  <Command.Item
                    key={`idx-${idx.key}`}
                    value={`index ${idx.name} ${idx.key}`}
                    onSelect={() => runAndClose(() => onSelectIndex?.(idx.key))}
                    className="p91-cmdk-item flex items-center justify-between px-2.5 py-2 rounded-lg cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <Layers className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                      <span className="font-semibold text-white">{idx.name}</span>
                      <span className="text-[11px] text-gray-400 truncate">({idx.count} constituents)</span>
                    </div>
                    <span className="text-[10px] font-mono text-blue-400">Scan →</span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            {/* Default Top Picks & Quick Navigation when query is empty */}
            {!query.trim() && topPicks.length > 0 && (
              <Command.Group heading="Top Ranked Setups (Monday Watchlist)" className="p91-cmdk-group">
                {topPicks.map((s) => (
                  <Command.Item
                    key={`top-${s.symbol}`}
                    value={`top ${s.symbol} ${s.company_name}`}
                    onSelect={() => runAndClose(() => onSelectStock?.(s.symbol))}
                    className="p91-cmdk-item flex items-center justify-between px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <TrendingUp className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      <span className="font-mono font-bold text-white">{s.symbol}</span>
                      <span className="text-gray-400 truncate">{s.company_name}</span>
                    </div>
                    <div className="flex items-center gap-2.5 font-mono text-[11px] shrink-0">
                      <span className="text-gray-300">{formatINR(s.ltp)}</span>
                      <span className="font-bold text-emerald-400">{s.confluence_score}/100</span>
                    </div>
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            {!query.trim() && (
              <>
                <Command.Group heading="Views & Navigation" className="p91-cmdk-group">
                  <Command.Item
                    value="monday watchlist top 15"
                    onSelect={() => runAndClose(() => onSelectTab?.('MONDAY_WATCHLIST'))}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Calendar className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">Monday 08:00 AM Watchlist (Top 15)</span>
                  </Command.Item>
                  <Command.Item
                    value="index scanner"
                    onSelect={() => runAndClose(() => onSelectTab?.('INDEX_SCAN'))}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Zap className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">On-Demand Index Scanner</span>
                  </Command.Item>
                  <Command.Item
                    value="positions demat portfolio"
                    onSelect={() => runAndClose(() => onSelectTab?.('PORTFOLIO_POSITIONS'))}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Briefcase className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">Positions & Demat</span>
                  </Command.Item>
                  <Command.Item
                    value="ipo tracker listed open upcoming"
                    onSelect={() => runAndClose(() => onSelectTab?.('RECENT_IPOS'))}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Rocket className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">IPO Tracker</span>
                  </Command.Item>
                </Command.Group>

                <Command.Group heading="Scan Sector Index" className="p91-cmdk-group">
                  <div className="grid grid-cols-2 gap-1">
                    {ALL_INDICES.map((idx) => (
                      <Command.Item
                        key={idx.key}
                        value={`scan ${idx.label}`}
                        onSelect={() => runAndClose(() => onSelectIndex?.(idx.key))}
                        className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                      >
                        <Layers className="w-3 h-3 text-blue-400 shrink-0" />
                        <span className="text-gray-200 truncate">{idx.label}</span>
                      </Command.Item>
                    ))}
                  </div>
                </Command.Group>

                <Command.Group heading="Terminal Actions" className="p91-cmdk-group">
                  <Command.Item
                    value="nifty 50 benchmark chart"
                    onSelect={() => runAndClose(onOpenNiftyChart)}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <BarChart2 className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">Open NIFTY 50 Benchmark Chart</span>
                  </Command.Item>
                  <Command.Item
                    value="ai market pulse brief"
                    onSelect={() => runAndClose(onToggleBrief)}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">Toggle AI Market Pulse Brief</span>
                  </Command.Item>
                  <Command.Item
                    value="open demat wallet cash"
                    onSelect={() => runAndClose(onOpenDemat)}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    <Wallet className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-gray-200 font-medium">Open Demat Wallet Breakdown</span>
                  </Command.Item>
                  <Command.Item
                    value="toggle light dark theme"
                    onSelect={() => runAndClose(onToggleTheme)}
                    className="p91-cmdk-item flex items-center gap-2 px-2.5 py-1.5 rounded-lg cursor-pointer"
                  >
                    {theme === 'light' ? (
                      <Moon className="w-3.5 h-3.5 text-blue-400" />
                    ) : (
                      <Sun className="w-3.5 h-3.5 text-amber-400" />
                    )}
                    <span className="text-gray-200 font-medium">
                      Switch to {theme === 'light' ? 'Dark Terminal' : 'Light Mode (Navy + Mist)'}
                    </span>
                  </Command.Item>
                </Command.Group>
              </>
            )}
          </Command.List>

          {/* Keyboard Footer Hint */}
          <div className="px-3.5 py-2 border-t border-[#1b2336] bg-[#090d16] flex items-center justify-between text-[10px] font-mono text-gray-500">
            <div className="flex items-center gap-3">
              <span>↑↓ Navigate</span>
              <span>↵ Select</span>
              <span>ESC Close</span>
            </div>
            <span>⌘K Command Search</span>
          </div>
        </Command>
      </div>
    </div>
  );
}
