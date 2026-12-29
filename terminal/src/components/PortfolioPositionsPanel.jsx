import React, { useState, useEffect } from 'react';
import { Zap, Play, Pause, RefreshCw, ShieldAlert, Target, ShoppingBag, ArrowUpRight, TrendingUp, TrendingDown, CheckCircle2, AlertCircle, PhoneCall, ShieldCheck, X, LogOut, Loader2, BookOpen, ChevronUp, ChevronDown, Pencil, Check, BarChart3 } from 'lucide-react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip } from 'recharts';
import { api } from '../services/api';
import { formatINR } from '../utils/formatters';
import InfoTooltip from './InfoTooltip';

export default function PortfolioPositionsPanel({
  demat,
  searchQuery,
  autotrader,
  whatsAppPhone,
  onOpenWhatsAppModal,
  onToggleAutotrader,
  onRunCycle,
  onExitPosition,
  onSelectStock,
  isRefreshing
}) {
  const [exitTarget, setExitTarget] = useState(null);
  const [isExiting, setIsExiting] = useState(false);
  const [isRunningCycle, setIsRunningCycle] = useState(false);
  const [isTogglingTrader, setIsTogglingTrader] = useState(false);
  const [isResettingKs, setIsResettingKs] = useState(false);
  const [ksClearedLocal, setKsClearedLocal] = useState(false);

  // Settled Order & Trade History from Supabase
  const [historyOrders, setHistoryOrders] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [historyFilter, setHistoryFilter] = useState('ALL'); // 'ALL' | 'BUY' | 'SELL'
  const [activeSubTab, setActiveSubTab] = useState('HOLDINGS'); // 'HOLDINGS' | 'SURVEILLANCE' | 'JOURNAL' | 'HISTORY'
  const [rosterFilter, setRosterFilter] = useState('ALL'); // 'ALL' | 'NEAR_TARGET' | 'NEAR_SL'
  const [holdingsFilter, setHoldingsFilter] = useState('ALL'); // 'ALL' | 'PROFIT' | 'LOSS'
  const [holdingsSort, setHoldingsSort] = useState('DEFAULT'); // 'DEFAULT' | 'PNL_DESC' | 'PNL_ASC'
  const [showAllRoster, setShowAllRoster] = useState(false);
  const [showAllHoldings, setShowAllHoldings] = useState(false);
  const [tgStatus, setTgStatus] = useState(() => ({
    linked: localStorage.getItem('pulse91_tg_linked') === 'true',
    username: localStorage.getItem('pulse91_tg_username') || null
  }));
  const [isEditingCap, setIsEditingCap] = useState(false);
  const [capInput, setCapInput] = useState(String(autotrader?.max_capital_per_trade || 3000));
  const [maxPosInput, setMaxPosInput] = useState(String(autotrader?.max_open_positions || 3));
  const [isSavingCap, setIsSavingCap] = useState(false);

  const handleSaveAllocation = async () => {
    const cap = Number(capInput);
    const maxPos = Number(maxPosInput);
    if (!Number.isFinite(cap) || cap < 100 || !Number.isFinite(maxPos) || maxPos < 1) return;
    setIsSavingCap(true);
    try {
      await api.trade.updateAutotraderConfig({
        max_capital_per_trade: cap,
        max_open_positions: maxPos
      });
      setIsEditingCap(false);
      if (autotrader) {
        autotrader.max_capital_per_trade = cap;
        autotrader.max_open_positions = maxPos;
      }
    } catch (err) {
      console.warn('Failed to update allocation:', err);
    } finally {
      setIsSavingCap(false);
    }
  };

  useEffect(() => {
    api.alerts.getConfig()
      .then((data) => {
        setTgStatus({
          linked: Boolean(data?.is_telegram_linked),
          username: data?.telegram_username || null
        });
      })
      .catch(() => {});
  }, []);

  const fetchOrderHistory = async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await api.trade.getHistory();
      setHistoryOrders(data?.orders || []);
    } catch (err) {
      setHistoryError(err?.message || 'Failed to load trade history.');
    } finally {
      setHistoryLoading(false);
    }
  };

  useEffect(() => {
    fetchOrderHistory();
    api.trade.getAnalytics(demat?.mode)
      .then((res) => { if (res?.success) setAnalytics(res); })
      .catch(() => {});
  }, [demat?.account_id, demat?.available_cash, demat?.holdings_count, demat?.mode]);

  const filterByQuery = (item) => {
    if (!searchQuery?.trim()) return true;
    const q = searchQuery.toLowerCase().trim();
    const sym = (item.trading_symbol || item.symbol || '').toLowerCase();
    const name = (item.company_name || '').toLowerCase();
    return sym.includes(q) || name.includes(q);
  };

  const holdings = (demat?.holdings || []).filter(filterByQuery);
  const positions = (demat?.positions || []).filter(filterByQuery);
  const managed = autotrader?.managed_positions || [];
  const logs = autotrader?.recent_logs || [];
  const isActive = autotrader?.is_active ?? false;

  const handleConfirmExit = async () => {
    if (!exitTarget) return;
    setIsExiting(true);
    try {
      await onExitPosition(exitTarget.symbol);
      setExitTarget(null);
    } finally {
      setIsExiting(false);
    }
  };

  return (
    <div className="space-y-6">
      {autotrader?.kill_switch_active && !ksClearedLocal && (
        <div className="bg-rose-500/10 border border-rose-500/40 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <div className="text-xs">
              <strong className="text-rose-300 block">Auto-Trader Kill Switch Active (New BUYs Paused)</strong>
              <span className="text-gray-300 font-mono text-[11px]">
                {autotrader.kill_switch_reason || 'Safety halt triggered after a failed Stop-Loss attachment.'}
              </span>
            </div>
          </div>
          <button
            type="button"
            disabled={isResettingKs}
            onClick={async () => {
              setIsResettingKs(true);
              try {
                await api.trade.resetKillSwitch();
                setKsClearedLocal(true);
                if (autotrader) {
                  autotrader.kill_switch_active = false;
                  autotrader.kill_switch_reason = null;
                }
              } catch (err) {
                console.warn('Failed to reset kill switch:', err);
              } finally {
                setIsResettingKs(false);
              }
            }}
            className="px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/40 text-rose-100 text-xs font-semibold shrink-0 disabled:opacity-50 cursor-pointer"
          >
            {isResettingKs ? 'Resetting...' : 'Reset Kill Switch'}
          </button>
        </div>
      )}

      {demat?.broker_auth_expired && (
        <div className="bg-red-500/10 border border-red-500/40 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
            <div className="text-xs">
              <strong className="text-red-300 block">Broker Session Expired ({demat.broker})</strong>
              <span className="text-gray-300">{demat.broker_auth_error || 'Your daily broker API key/session expired. Reconnect via the broker badge in the top navbar (or add a TOTP Secret for auto-rotation).'}</span>
            </div>
          </div>
        </div>
      )}

      {/* 1. Autonomous Quant Execution Controller */}
      <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl">
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 pb-4 border-b border-[#1b2336]">
          <div className="flex items-center gap-3">
            <div className={`p-2 rounded-xl ${
              isActive
                ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 shadow-md'
                : 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
            }`}>
              <Zap className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-white tracking-tight">
                  Autonomous Quant Auto-Trader Daemon
                </h2>
                <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase tracking-wider ${
                  isActive
                    ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/35'
                    : 'bg-gray-800 text-gray-400 border border-gray-700'
                }`}>
                  {isActive ? '● ACTIVE & SCANNING' : '○ PAUSED'}
                </span>
              </div>
              <p className="text-xs text-gray-400 mt-1">
                Monitors high-confluence setups. Automatically enters at VCP breakout pivots, books profit at dynamic ATR Target 1, cuts loss at trailing Stop-Loss, and dispatches instant trade alerts.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
            <button
              disabled={isRunningCycle}
              onClick={async () => {
                setIsRunningCycle(true);
                try {
                  await onRunCycle?.();
                } finally {
                  setIsRunningCycle(false);
                }
              }}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#151c2b] hover:bg-[#1e273d] text-gray-300 border border-[#243048] text-xs font-semibold transition-all disabled:opacity-50 cursor-pointer"
              title="Run 1 instant evaluation cycle across all positions & setups"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-cyan-400 ${isRunningCycle ? 'animate-spin' : ''}`} />
              <span>{isRunningCycle ? 'Evaluating...' : 'Evaluate Cycle'}</span>
            </button>

            <button
              disabled={isTogglingTrader}
              onClick={async () => {
                setIsTogglingTrader(true);
                try {
                  await onToggleAutotrader?.();
                } finally {
                  setIsTogglingTrader(false);
                }
              }}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all shadow-md disabled:opacity-50 cursor-pointer ${
                isActive
                  ? 'bg-red-500/20 hover:bg-red-500/30 text-red-400 border border-red-500/50'
                  : 'bg-emerald-600 hover:bg-emerald-500 text-white shadow-emerald-900/30'
              }`}
            >
              {isTogglingTrader ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : isActive ? (
                <Pause className="w-4 h-4" />
              ) : (
                <Play className="w-4 h-4" />
              )}
              <span>
                {isTogglingTrader
                  ? isActive
                    ? 'Pausing...'
                    : 'Activating...'
                  : isActive
                  ? 'Pause Auto-Trader'
                  : 'Activate Auto-Trader'}
              </span>
            </button>
          </div>
        </div>

        {/* Quant Execution Strategy Rules */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mt-4 text-xs">
          <div className="bg-[#121724] border border-[#1b2336] p-3 rounded-lg flex items-center gap-2.5">
            <Target className="w-4 h-4 text-emerald-400 shrink-0" />
            <div>
              <span className="text-[10px] text-gray-400 font-semibold flex items-center gap-1 uppercase">
                <span>Auto-Sell Target</span>
                <InfoTooltip text="Auto-Trader books profit at 2× Stop-Loss distance (1:2 R:R) only on positions opened by Auto-Trader." />
              </span>
              <strong className="text-emerald-400 font-mono text-sm">Dynamic ATR (1:2 R:R)</strong>
            </div>
          </div>

          <div className="bg-[#121724] border border-[#1b2336] p-3 rounded-lg flex items-center gap-2.5">
            <ShieldAlert className="w-4 h-4 text-red-400 shrink-0" />
            <div>
              <span className="text-[10px] text-gray-400 font-semibold flex items-center gap-1 uppercase">
                <span>Auto-Cut Loss</span>
                <InfoTooltip text="Volatility-based Stop-Loss (max of 1.5× 14-day ATR or 2%). Never auto-sells pre-existing Demat holdings." />
              </span>
              <strong className="text-red-400 font-mono text-sm">Dynamic ATR Defense</strong>
            </div>
          </div>

          <div className="bg-[#121724] border border-[#1b2336] p-3 rounded-lg flex items-center justify-between gap-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <ShoppingBag className="w-4 h-4 text-cyan-400 shrink-0" />
              <div className="min-w-0">
                <span className="text-[10px] text-gray-400 font-semibold flex items-center gap-1 uppercase">
                  <span>Max Allocation / Position</span>
                  <InfoTooltip text={`Auto-Trader cap: spends up to ₹${Number(autotrader?.max_capital_per_trade || 3000).toLocaleString('en-IN')} per automated trade and keeps at most ${autotrader?.max_open_positions || 3} Auto-Trader stocks open at once. Manual 1-Click Buy has no cap.`} />
                </span>
                {isEditingCap ? (
                  <div className="flex items-center gap-1.5 mt-1">
                    <input
                      type="number"
                      min="100"
                      step="500"
                      value={capInput}
                      onChange={(e) => setCapInput(e.target.value)}
                      className="w-20 bg-[#181f30] border border-[#2a3652] rounded px-1.5 py-0.5 text-xs font-mono text-white"
                      title="Max ₹ per Auto-Trader trade"
                    />
                    <span className="text-[10px] text-gray-400">Max</span>
                    <input
                      type="number"
                      min="1"
                      max="25"
                      value={maxPosInput}
                      onChange={(e) => setMaxPosInput(e.target.value)}
                      className="w-12 bg-[#181f30] border border-[#2a3652] rounded px-1.5 py-0.5 text-xs font-mono text-white"
                      title="Max open Auto-Trader setups"
                    />
                    <button
                      type="button"
                      onClick={handleSaveAllocation}
                      disabled={isSavingCap}
                      className="p-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer"
                      title="Save"
                    >
                      <Check className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsEditingCap(false)}
                      className="p-1 rounded bg-[#1a2234] text-gray-400 hover:text-white cursor-pointer"
                      title="Cancel"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ) : (
                  <strong className="text-white font-mono text-sm">
                    ₹{Number(autotrader?.max_capital_per_trade || 3000).toLocaleString('en-IN')} (Max {autotrader?.max_open_positions || 3} Setups)
                  </strong>
                )}
              </div>
            </div>
            {!isEditingCap && (
              <button
                type="button"
                onClick={() => {
                  setCapInput(String(autotrader?.max_capital_per_trade || 3000));
                  setMaxPosInput(String(autotrader?.max_open_positions || 3));
                  setIsEditingCap(true);
                }}
                className="p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#222b40] text-gray-400 hover:text-emerald-400 transition-colors shrink-0 cursor-pointer"
                title="Edit Auto-Trader Allocation"
              >
                <Pencil className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="bg-[#121724] border border-[#1b2336] p-3 rounded-lg flex items-center justify-between gap-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <PhoneCall className={`w-4 h-4 shrink-0 ${tgStatus.linked ? 'text-emerald-400' : 'text-gray-500'}`} />
              <div>
                <span className="text-[10px] text-gray-400 font-semibold block uppercase">Trade Alert Target</span>
                {tgStatus.linked ? (
                  <strong className="text-emerald-400 font-mono text-xs">
                    Telegram ({tgStatus.username ? `@${tgStatus.username}` : 'Linked'})
                  </strong>
                ) : (
                  <span className="text-amber-400 font-mono text-xs">Not Linked</span>
                )}
              </div>
            </div>
            {!tgStatus.linked && onOpenWhatsAppModal && (
              <button
                onClick={onOpenWhatsAppModal}
                className="px-2 py-1 rounded bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-emerald-400 text-[10px] font-semibold transition-all shrink-0 cursor-pointer"
              >
                Link Now
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Sub-Tab Navigation (Holdings vs Surveillance vs Order History) */}
      <div className="flex items-center gap-2 overflow-x-auto no-scrollbar border-b border-[#1b2336] pb-3">
        {[
          { key: 'HOLDINGS', label: `Holdings & Positions (${holdings.length + positions.length})`, icon: ShoppingBag },
          { key: 'SURVEILLANCE', label: `Auto-Trader Surveillance (${managed.length})`, icon: ShieldCheck },
          { key: 'JOURNAL', label: `Trade Journal (${analytics?.summary?.total_closed_trades || 0})`, icon: BarChart3 },
          { key: 'HISTORY', label: `Order History (${historyOrders.length})`, icon: BookOpen }
        ].map((tab) => {
          const Icon = tab.icon;
          const isTabActive = activeSubTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveSubTab(tab.key)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                isTabActive
                  ? 'bg-emerald-500/20 border border-emerald-500/60 text-emerald-300 shadow-sm'
                  : 'bg-[#121724] border border-[#1e2638] text-gray-400 hover:text-white hover:bg-[#182133]'
              }`}
            >
              <Icon className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* 1.5 Auto-Trader Live Surveillance Roster */}
      {activeSubTab === 'SURVEILLANCE' && (() => {
        const isNearTarget = (m) => {
          const ltp = m.current_ltp || m.entry_price;
          const tgt = m.target_1 || (m.entry_price * 1.05);
          return ltp >= tgt * 0.99;
        };
        const isNearSl = (m) => {
          const ltp = m.current_ltp || m.entry_price;
          const sl = m.stop_loss || (m.entry_price * 0.97);
          return ltp <= sl * 1.015;
        };
        const nearTargetCount = managed.filter(isNearTarget).length;
        const nearSlCount = managed.filter(isNearSl).length;
        const filteredManaged = managed.filter((m) => {
          if (rosterFilter === 'NEAR_TARGET') return isNearTarget(m);
          if (rosterFilter === 'NEAR_SL') return isNearSl(m);
          return true;
        });

        return (
      <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[#1b2336] mb-4">
          <div>
            <h3 className="text-sm font-bold text-white tracking-tight flex items-center gap-2 flex-wrap">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              <span>Auto-Trader Active Surveillance Roster</span>
              <span className="text-[10px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2 py-0.5 rounded-full font-bold">
                {managed.length} Positions
              </span>
            </h3>
            <p className="text-xs text-gray-400 mt-0.5">
              Live tick monitoring. Filter by Target or Stop-Loss alerts to focus on actionable setups.
            </p>
          </div>
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold">
              {[
                { key: 'ALL', label: `All (${managed.length})` },
                { key: 'NEAR_TARGET', label: `Near Target (${nearTargetCount})` },
                { key: 'NEAR_SL', label: `SL Alert (${nearSlCount})` }
              ].map((pill) => (
                <button
                  key={pill.key}
                  type="button"
                  onClick={() => setRosterFilter(pill.key)}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                    rosterFilter === pill.key
                      ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {pill.label}
                </button>
              ))}
            </div>
            <span className={`text-[11px] font-mono font-semibold px-2.5 py-1 rounded-lg border flex items-center gap-1.5 ${
              isActive
                ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                : 'bg-amber-500/10 text-amber-400 border-amber-500/30'
            }`}>
              <span className={`w-2 h-2 rounded-full ${isActive ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'}`}></span>
              {isActive ? 'Live Monitoring Active' : 'Auto-Execution Paused'}
            </span>
          </div>
        </div>

        {filteredManaged.length === 0 ? (
          <div className="py-6 text-center text-gray-500 font-mono text-xs bg-[#090d16] rounded-lg border border-[#151c2d]">
            {managed.length === 0
              ? 'No stocks currently under Auto-Trader surveillance. Click "Activate Auto-Trader" above to auto-sync your Demat holdings.'
              : 'No positions match this filter.'}
          </div>
        ) : (
          <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {(showAllRoster ? filteredManaged : filteredManaged.slice(0, 9)).map((m) => {
              const ltp = m.current_ltp || m.entry_price;
              const pnl = m.unrealized_pnl ?? ((ltp - m.entry_price) * m.quantity);
              const pnlPct = m.unrealized_pnl_pct ?? (((ltp - m.entry_price) / (m.entry_price || 1)) * 100);
              const isProfit = pnl >= 0;

              return (
                <div
                  key={m.symbol}
                  onClick={() => onSelectStock && onSelectStock(m.symbol)}
                  className="bg-[#101522] border border-[#1e273c] hover:border-emerald-500/40 rounded-xl p-3.5 transition-all cursor-pointer group"
                >
                  <div className="flex items-center justify-between pb-2 border-b border-[#182133]">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-white group-hover:text-emerald-400 transition-colors">
                        {m.symbol}
                      </span>
                      <span className="text-[10px] font-mono text-gray-400 bg-[#161d2d] px-1.5 py-0.5 rounded">
                        {m.quantity} Qty
                      </span>
                    </div>
                    <span className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded ${
                      m.health === 'NEAR_TARGET'
                        ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 animate-pulse'
                        : m.health === 'NEAR_STOP_LOSS'
                        ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40 animate-pulse'
                        : 'bg-[#151e2f] text-gray-300 border border-[#223048]'
                    }`}>
                      {m.health === 'NEAR_TARGET' ? '🎯 Near Target' : (m.health === 'NEAR_STOP_LOSS' ? '⚠️ Near SL' : '● Safe & Active')}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2 mt-2.5 font-mono text-xs">
                    <div>
                      <span className="text-[10px] text-gray-400 block uppercase">Entry / LTP</span>
                      <div className="flex items-center gap-1.5 mt-0.5">
                        <span className="text-gray-400">₹{m.entry_price?.toFixed(2)}</span>
                        <span className="text-gray-600">→</span>
                        <strong className="text-white font-bold">₹{ltp?.toFixed(2)}</strong>
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="text-[10px] text-gray-400 block uppercase">PnL</span>
                      <strong className={`font-bold block mt-0.5 ${isProfit ? 'text-emerald-400' : 'text-red-400'}`}>
                        {pnl > 0 ? '+' : ''}₹{pnl.toFixed(2)} ({pnlPct > 0 ? '+' : ''}{pnlPct.toFixed(2)}%)
                      </strong>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 mt-2.5 pt-2 border-t border-[#182133] font-mono text-[11px]">
                    <div className="p-1.5 bg-[#0a0e17] rounded border border-emerald-500/20">
                      <div className="flex items-center justify-between">
                        <span className="text-gray-400 text-[9px] uppercase">Target 1</span>
                        <span className="text-emerald-400 text-[10px] font-bold">₹{m.target_1?.toFixed(2)}</span>
                      </div>
                      <span className="text-[9px] text-emerald-400/80 block mt-0.5">
                        {m.dist_to_target_pct > 0 ? `${m.dist_to_target_pct}% away` : 'Reached!'}
                      </span>
                    </div>

                    <div className="p-1.5 bg-[#0a0e17] rounded border border-rose-500/20">
                      <div className="flex items-center justify-between">
                        <span className="text-gray-400 text-[9px] uppercase">Stop-Loss</span>
                        <span className="text-rose-400 text-[10px] font-bold">₹{m.stop_loss?.toFixed(2)}</span>
                      </div>
                      <span className="text-[9px] text-rose-400/80 block mt-0.5">
                        {m.dist_to_sl_pct > 0 ? `${m.dist_to_sl_pct}% buffer` : 'Breached!'}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
          {filteredManaged.length > 9 && (
            <div className="mt-3 flex justify-center">
              <button
                type="button"
                onClick={() => setShowAllRoster((v) => !v)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[#141a29] hover:bg-[#1c253a] border border-[#222b40] text-xs font-mono text-emerald-400 transition-colors cursor-pointer"
              >
                {showAllRoster ? (
                  <>
                    <ChevronUp className="w-3.5 h-3.5" />
                    <span>Show Top 9</span>
                  </>
                ) : (
                  <>
                    <ChevronDown className="w-3.5 h-3.5" />
                    <span>Show All {filteredManaged.length} Positions</span>
                  </>
                )}
              </button>
            </div>
          )}
          </>
        )}
      </div>
        );
      })()}

      {/* 2. Demat Holdings & Open Positions (With Explicit SELL Buttons) */}
      {activeSubTab === 'HOLDINGS' && (() => {
        const calcHoldingPnl = (h) => {
          const buyPrice = h.avg_buy_price ?? h.buy_price ?? 0;
          const ltp = h.ltp ?? h.current_price ?? buyPrice;
          return h.unrealized_pnl ?? h.pnl ?? ((ltp - buyPrice) * h.quantity);
        };
        const filteredHoldings = holdings
          .filter((h) => {
            const pnl = calcHoldingPnl(h);
            if (holdingsFilter === 'PROFIT') return pnl >= 0;
            if (holdingsFilter === 'LOSS') return pnl < 0;
            return true;
          })
          .sort((a, b) => {
            if (holdingsSort === 'PNL_DESC') return calcHoldingPnl(b) - calcHoldingPnl(a);
            if (holdingsSort === 'PNL_ASC') return calcHoldingPnl(a) - calcHoldingPnl(b);
            return 0;
          });

        return (
      <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[#1b2336] mb-4">
          <div>
            <h3 className="text-sm font-bold text-white tracking-tight flex items-center gap-2 flex-wrap">
              <span>Active Portfolio & Open Positions</span>
              <span className="text-[11px] font-mono bg-[#161d2d] text-emerald-400 border border-[#222b40] px-2 py-0.5 rounded-full">
                {holdings.length + positions.length} Open Deals
              </span>
            </h3>
            <p className="text-xs text-gray-400 mt-0.5">
              Live Demat tracking. Click <strong>Sell / Exit</strong> on any holding to execute square-off and dispatch instant trade alert.
            </p>
          </div>

          <div className="flex items-center gap-3 flex-wrap shrink-0">
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold">
              {[
                { key: 'ALL', label: 'All' },
                { key: 'PROFIT', label: 'Profit' },
                { key: 'LOSS', label: 'Loss' }
              ].map((pill) => (
                <button
                  key={pill.key}
                  type="button"
                  onClick={() => setHoldingsFilter(pill.key)}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                    holdingsFilter === pill.key
                      ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {pill.label}
                </button>
              ))}
            </div>
            <select
              value={holdingsSort}
              onChange={(e) => setHoldingsSort(e.target.value)}
              className="bg-[#131a29] border border-[#20293d] rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-gray-300 focus:outline-none focus:border-emerald-500/50 cursor-pointer"
            >
              <option value="DEFAULT">Sort: Default</option>
              <option value="PNL_DESC">P&L: High → Low</option>
              <option value="PNL_ASC">P&L: Low → High</option>
            </select>
            <div className="font-mono text-right">
              <div className="text-[10px] text-gray-400 uppercase">Unrealized PnL</div>
              <div className={`text-base font-bold ${
                (demat?.total_unrealized_pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'
              }`}>
                {(demat?.total_unrealized_pnl ?? 0) >= 0 ? '+' : '-'}₹{Math.abs(demat?.total_unrealized_pnl ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
            </div>
          </div>
        </div>

        {filteredHoldings.length === 0 && positions.length === 0 ? (
          <div className="py-8 text-center text-gray-500 font-mono text-xs">
            {holdings.length === 0 && positions.length === 0
              ? 'No open positions or holdings in Demat. Use 1-Click Buy or activate Auto-Trader.'
              : 'No holdings match this filter.'}
          </div>
        ) : (
          <>
          <div className="overflow-x-auto no-scrollbar">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#1b2336] text-gray-400 font-semibold uppercase tracking-wider text-[11px]">
                  <th className="py-3 px-3">Ticker</th>
                  <th className="py-3 px-3">Type</th>
                  <th className="py-3 px-3 text-right">Qty</th>
                  <th className="py-3 px-3 text-right">Buy Price</th>
                  <th className="py-3 px-3 text-right">Current LTP</th>
                  <th className="py-3 px-3 text-right">Current Value</th>
                  <th className="py-3 px-3 text-right">Unrealized PnL</th>
                  <th className="py-3 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#161d2d]">
                {/* 1. Open Intraday / Swing Positions */}
                {positions.map((pos) => {
                  const ltp = pos.ltp ?? pos.current_price ?? pos.entry_price;
                  const pnl = pos.unrealized_pnl ?? ((ltp - pos.entry_price) * pos.quantity);
                  const pnlPct = pos.pnl_pct ?? (((ltp - pos.entry_price) / (pos.entry_price || 1)) * 100);
                  const isPositive = pnl >= 0;

                  return (
                    <tr
                      key={pos.position_id || pos.symbol}
                      className="hover:bg-[#131926] transition-colors cursor-pointer"
                      onClick={() => onSelectStock(pos.symbol)}
                    >
                      <td className="py-3 px-3">
                        <div className="font-mono font-bold text-white flex items-center gap-1.5">
                          {pos.symbol}
                          <ArrowUpRight className="w-3.5 h-3.5 text-gray-500" />
                        </div>
                      </td>
                      <td className="py-3 px-3">
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 font-semibold">
                          MIS (Swing)
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono text-right text-gray-200">{pos.quantity}</td>
                      <td className="py-3 px-3 font-mono text-right text-gray-300">
                        ₹{pos.entry_price?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-3 font-mono text-right font-bold text-white">
                        ₹{ltp?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-3 font-mono text-right text-gray-200">
                        ₹{(pos.current_value ?? (pos.quantity * ltp)).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className={`py-3 px-3 font-mono text-right font-bold ${
                        isPositive ? 'text-emerald-400' : 'text-red-400'
                      }`}>
                        {pnl > 0 ? '+' : ''}₹{pnl.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ({pnlPct > 0 ? '+' : ''}{pnlPct.toFixed(2)}%)
                      </td>
                      <td className="py-3 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => setExitTarget({
                            symbol: pos.symbol,
                            companyName: pos.company_name || pos.symbol,
                            quantity: pos.quantity,
                            product: 'MIS',
                            buyPrice: pos.entry_price,
                            ltp: ltp,
                            currentValue: pos.quantity * ltp,
                            pnl: pnl,
                            pnlPct: pnlPct
                          })}
                          className="px-3 py-1 rounded bg-red-600/20 hover:bg-red-600 text-red-400 hover:text-white border border-red-500/40 text-xs font-semibold transition-all cursor-pointer"
                        >
                          Sell / Exit
                        </button>
                      </td>
                    </tr>
                  );
                })}

                {/* 2. Demat Delivery Holdings */}
                {(showAllHoldings ? filteredHoldings : filteredHoldings.slice(0, 12)).map((h) => {
                  const buyPrice = h.avg_buy_price ?? h.buy_price ?? 0;
                  const ltp = h.ltp ?? h.current_price ?? buyPrice;
                  const pnl = h.unrealized_pnl ?? h.pnl ?? ((ltp - buyPrice) * h.quantity);
                  const pnlPct = h.pnl_pct ?? (((ltp - buyPrice) / (buyPrice || 1)) * 100);
                  const isPositive = pnl >= 0;

                  return (
                    <tr
                      key={h.symbol}
                      className="hover:bg-[#131926] transition-colors cursor-pointer"
                      onClick={() => onSelectStock(h.symbol)}
                    >
                      <td className="py-3 px-3">
                        <div className="font-mono font-bold text-white flex items-center gap-1.5">
                          {h.symbol}
                          <ArrowUpRight className="w-3.5 h-3.5 text-gray-500" />
                        </div>
                      </td>
                      <td className="py-3 px-3">
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-semibold">
                          CNC (Demat)
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono text-right text-gray-200">{h.quantity}</td>
                      <td className="py-3 px-3 font-mono text-right text-gray-300">
                        ₹{buyPrice?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-3 font-mono text-right font-bold text-white">
                        ₹{ltp?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-3 font-mono text-right text-gray-200">
                        ₹{(h.current_value ?? (h.quantity * ltp)).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className={`py-3 px-3 font-mono text-right font-bold ${
                        isPositive ? 'text-emerald-400' : 'text-red-400'
                      }`}>
                        {pnl > 0 ? '+' : ''}₹{pnl.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ({pnlPct > 0 ? '+' : ''}{pnlPct.toFixed(2)}%)
                      </td>
                      <td className="py-3 px-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => setExitTarget({
                            symbol: h.symbol,
                            companyName: h.company_name || h.symbol,
                            quantity: h.quantity,
                            product: 'CNC',
                            buyPrice: buyPrice,
                            ltp: ltp,
                            currentValue: h.current_value ?? (h.quantity * ltp),
                            pnl: pnl,
                            pnlPct: pnlPct
                          })}
                          className="px-3 py-1 rounded bg-red-600/20 hover:bg-red-600 text-red-400 hover:text-white border border-red-500/40 text-xs font-semibold transition-all cursor-pointer"
                        >
                          Sell / Exit
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {filteredHoldings.length > 12 && (
            <div className="mt-3 flex justify-center">
              <button
                type="button"
                onClick={() => setShowAllHoldings((v) => !v)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[#141a29] hover:bg-[#1c253a] border border-[#222b40] text-xs font-mono text-emerald-400 transition-colors cursor-pointer"
              >
                {showAllHoldings ? (
                  <>
                    <ChevronUp className="w-3.5 h-3.5" />
                    <span>Show Top 12</span>
                  </>
                ) : (
                  <>
                    <ChevronDown className="w-3.5 h-3.5" />
                    <span>Show All {filteredHoldings.length} Holdings</span>
                  </>
                )}
              </button>
            </div>
          )}
          </>
        )}
      </div>
        );
      })()}

      {/* 3. Order & Settled Trade History (Persisted in Supabase) */}
      {activeSubTab === 'HISTORY' && (
      <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3.5 border-b border-[#1b2336] mb-4 gap-3">
          <div>
            <h3 className="text-sm font-bold text-white tracking-tight flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-emerald-400" />
              <span>Order & Settled Trade History</span>
              <span className="text-[10px] font-mono text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded-full border border-emerald-500/25">
                {historyOrders.length} Orders
              </span>
            </h3>
            <p className="text-xs text-gray-400 mt-0.5">
              Complete audit ledger of executed Buy & Settled Sell orders synced with Supabase.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 text-[11px] font-semibold">
              {[
                { key: 'ALL', label: 'All' },
                { key: 'BUY', label: 'Buys' },
                { key: 'SELL', label: 'Settled Sells' }
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setHistoryFilter(tab.key)}
                  className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                    historyFilter === tab.key
                      ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={fetchOrderHistory}
              disabled={historyLoading}
              className="flex items-center gap-1.5 text-xs bg-[#151c2b] hover:bg-[#1a2336] text-gray-300 border border-[#222b40] px-2.5 py-1.5 rounded-lg font-medium transition-colors disabled:opacity-50 cursor-pointer"
              title="Refresh Trade History"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${historyLoading ? 'animate-spin text-emerald-400' : ''}`} />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {historyError ? (
          <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{historyError}</span>
          </div>
        ) : historyLoading && historyOrders.length === 0 ? (
          <div className="py-8 flex items-center justify-center gap-2 text-gray-400 font-mono text-xs">
            <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
            <span>Loading order history...</span>
          </div>
        ) : (() => {
          const filteredOrders = historyOrders
            .filter(filterByQuery)
            .filter((o) => historyFilter === 'ALL' || String(o.side).toUpperCase() === historyFilter);

          if (filteredOrders.length === 0) {
            return (
              <div className="py-8 text-center text-gray-500 font-mono text-xs">
                {historyFilter === 'SELL'
                  ? 'No settled sell trades yet. When you sell/exit a holding, settled trades appear here.'
                  : 'No executed orders recorded for this account yet.'}
              </div>
            );
          }

          return (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-xs">
                <thead>
                  <tr className="border-b border-[#1b2336] text-gray-400 font-semibold uppercase tracking-wider text-[11px]">
                    <th className="py-2.5 px-3">Date / Time</th>
                    <th className="py-2.5 px-3">Ticker</th>
                    <th className="py-2.5 px-3">Side</th>
                    <th className="py-2.5 px-3">Product</th>
                    <th className="py-2.5 px-3 text-right">Qty</th>
                    <th className="py-2.5 px-3 text-right">Fill Price</th>
                    <th className="py-2.5 px-3 text-right">Total Value</th>
                    <th className="py-2.5 px-3 text-right">Target / SL</th>
                    <th className="py-2.5 px-3 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#161d2d]">
                  {filteredOrders.map((ord) => {
                    const isBuy = String(ord.side).toUpperCase() === 'BUY';
                    const totalVal = Number(ord.price || 0) * Number(ord.quantity || 0);
                    const timeStr = ord.created_at
                      ? new Date(ord.created_at).toLocaleString('en-IN', {
                          day: '2-digit',
                          month: 'short',
                          hour: '2-digit',
                          minute: '2-digit'
                        })
                      : ord.timestamp || '—';

                    return (
                      <tr
                        key={ord.order_id || ord.id}
                        className="hover:bg-[#131926] transition-colors cursor-pointer"
                        onClick={() => onSelectStock?.(ord.symbol)}
                      >
                        <td className="py-3 px-3 font-mono text-[11px] text-gray-400 whitespace-nowrap">
                          {timeStr}
                        </td>
                        <td className="py-3 px-3">
                          <div className="font-mono font-bold text-white flex items-center gap-1.5">
                            <span>{ord.symbol}</span>
                            <ArrowUpRight className="w-3 h-3 text-gray-500" />
                          </div>
                        </td>
                        <td className="py-3 px-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                              isBuy
                                ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                                : 'bg-red-500/15 text-red-400 border border-red-500/30'
                            }`}
                          >
                            {isBuy ? 'BUY' : 'SELL (SETTLED)'}
                          </span>
                        </td>
                        <td className="py-3 px-3 font-mono text-gray-300">{ord.product || 'CNC'}</td>
                        <td className="py-3 px-3 font-mono text-right text-gray-200">{ord.quantity}</td>
                        <td className="py-3 px-3 font-mono text-right text-white font-semibold">
                          {formatINR(ord.price)}
                        </td>
                        <td className="py-3 px-3 font-mono text-right text-gray-200">
                          {formatINR(totalVal)}
                        </td>
                        <td className="py-3 px-3 font-mono text-right text-[11px] whitespace-nowrap">
                          {ord.target_price || ord.sl_price ? (
                            <span>
                              <span className="text-emerald-400">
                                {ord.target_price ? formatINR(ord.target_price) : '—'}
                              </span>
                              <span className="text-gray-600"> / </span>
                              <span className="text-red-400">
                                {ord.sl_price ? formatINR(ord.sl_price) : '—'}
                              </span>
                            </span>
                          ) : (
                            <span className="text-gray-500">—</span>
                          )}
                        </td>
                        <td className="py-3 px-3 text-right">
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#151c2b] text-gray-300 border border-[#222b40] whitespace-nowrap">
                            {ord.status === 'AMO_EXECUTED' ? 'AMO Filled' : ord.status || 'Executed'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        })()}
      </div>
      )}

      {/* 3.5 FIFO Trade Journal & Cumulative Equity Curve */}
      {activeSubTab === 'JOURNAL' && (
        <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[#1b2336]">
            <div>
              <h3 className="text-base font-bold text-white tracking-tight flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-emerald-400" />
                <span>Trade Journal &amp; Equity Curve</span>
                <span className="text-[10px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 px-2 py-0.5 rounded">
                  FIFO Matched • {demat?.mode || 'SANDBOX'}
                </span>
              </h3>
              <p className="text-xs text-gray-400 mt-0.5">
                Realized performance across closed BUY → SELL round-trips in this account mode.
              </p>
            </div>
            {analytics?.summary?.unmatched_sells_count > 0 && (
              <span className="text-[11px] font-mono text-amber-400 bg-amber-500/10 border border-amber-500/25 px-2.5 py-1 rounded">
                {analytics.summary.unmatched_sells_count} pre-existing Demat sell(s) excluded from Win Rate
              </span>
            )}
          </div>

          {(() => {
            const sum = analytics?.summary || {};
            const curve = analytics?.equity_curve || [];
            const closed = analytics?.closed_trades || [];
            const pnlPositive = (sum.total_realized_pnl || 0) >= 0;

            return (
              <>
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                  <div className="bg-[#111622] border border-[#1b2336] rounded-lg p-3">
                    <span className="text-[10px] text-gray-400 uppercase font-semibold block">Win Rate</span>
                    <strong className="text-lg font-mono text-white">{sum.win_rate_pct ?? 0}%</strong>
                    <span className="text-[11px] font-mono text-gray-400 block">
                      {sum.wins || 0}W / {sum.losses || 0}L ({sum.total_closed_trades || 0} trades)
                    </span>
                  </div>
                  <div className="bg-[#111622] border border-[#1b2336] rounded-lg p-3">
                    <span className="text-[10px] text-gray-400 uppercase font-semibold block">Realized P&amp;L</span>
                    <strong className={`text-lg font-mono ${pnlPositive ? 'text-emerald-400' : 'text-red-400'}`}>
                      {pnlPositive ? '+' : ''}₹{Number(sum.total_realized_pnl || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </strong>
                    <span className="text-[11px] font-mono text-gray-400 block">Closed round-trips</span>
                  </div>
                  <div className="bg-[#111622] border border-[#1b2336] rounded-lg p-3">
                    <span className="text-[10px] text-gray-400 uppercase font-semibold block">Profit Factor</span>
                    <strong className="text-lg font-mono text-blue-400">{sum.profit_factor ?? 0}</strong>
                    <span className="text-[11px] font-mono text-gray-400 block">Gross Win / Gross Loss</span>
                  </div>
                  <div className="bg-[#111622] border border-[#1b2336] rounded-lg p-3">
                    <span className="text-[10px] text-gray-400 uppercase font-semibold block">Avg Win / Loss</span>
                    <strong className="text-sm font-mono text-emerald-400">+₹{Number(sum.avg_win_inr || 0).toLocaleString('en-IN')}</strong>
                    <span className="text-xs font-mono text-red-400 block">-₹{Number(sum.avg_loss_inr || 0).toLocaleString('en-IN')}</span>
                  </div>
                </div>

                {curve.length > 0 ? (
                  <div className="bg-[#090d16] border border-[#1b2336] rounded-xl p-4">
                    <span className="text-xs font-semibold text-gray-300 block mb-2">Cumulative Realized Equity Curve (₹)</span>
                    <div className="h-48 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={curve}>
                          <XAxis dataKey="label" tick={{ fill: '#64748b', fontSize: 10 }} />
                          <YAxis tick={{ fill: '#64748b', fontSize: 10 }} />
                          <Tooltip
                            contentStyle={{ backgroundColor: '#0c101a', borderColor: '#1e2638', fontSize: '11px' }}
                            formatter={(val) => [`₹${Number(val).toLocaleString('en-IN')}`, 'Cumulative P&L']}
                          />
                          <Area
                            type="monotone"
                            dataKey="cumulative_pnl"
                            stroke={pnlPositive ? '#10b981' : '#ef4444'}
                            fill={pnlPositive ? 'rgba(16,185,129,0.18)' : 'rgba(239,68,68,0.18)'}
                            strokeWidth={2}
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                ) : (
                  <div className="py-8 text-center text-xs font-mono text-gray-400 bg-[#090d16] border border-[#1b2336] rounded-xl">
                    No closed BUY → SELL round-trips recorded yet in {demat?.mode || 'SANDBOX'} mode.
                  </div>
                )}

                {closed.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="border-b border-[#1b2336] text-[10px] font-mono uppercase text-gray-400">
                          <th className="py-2 px-3">Symbol</th>
                          <th className="py-2 px-3">Qty</th>
                          <th className="py-2 px-3">Entry → Exit</th>
                          <th className="py-2 px-3 text-right">Realized P&amp;L</th>
                          <th className="py-2 px-3 text-right">Return</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#161d2d]">
                        {closed.slice(0, 25).map((t, i) => (
                          <tr key={`${t.symbol}-${i}`} className="hover:bg-[#121826]">
                            <td className="py-2.5 px-3 font-mono font-bold text-white">{t.symbol}</td>
                            <td className="py-2.5 px-3 font-mono text-gray-300">{t.quantity}</td>
                            <td className="py-2.5 px-3 font-mono text-gray-300">
                              ₹{t.entry_price} → ₹{t.exit_price}
                            </td>
                            <td className={`py-2.5 px-3 font-mono font-bold text-right ${t.pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                              {t.pnl >= 0 ? '+' : ''}₹{t.pnl.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                            </td>
                            <td className={`py-2.5 px-3 font-mono text-right ${t.pnl_pct >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                              {t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct}%
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            );
          })()}
        </div>
      )}

      {/* 4. Real-Time Auto-Trader Execution Logs (Only shown when Auto-Trader has events) */}
      {activeSubTab === 'HISTORY' && logs.length > 0 && (
      <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 shadow-xl">
        <div className="flex items-center justify-between pb-3 border-b border-[#1b2336] mb-3">
          <h3 className="text-sm font-bold text-white tracking-tight flex items-center gap-2">
            <span>Executed Deals & Alert Notification Feed</span>
            <span className="text-[10px] font-mono text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/20">
              Live Executions
            </span>
          </h3>
          <span className="text-xs text-gray-500 font-mono">
            {autotrader?.last_cycle_at
              ? `Last cycle: ${autotrader.last_cycle_at} · ${autotrader.last_cycle_mode || 'Auto'}`
              : 'Every deal triggers an automated trade alert receipt'}
          </span>
        </div>

        {logs.length === 0 ? (
          <div className="py-4 text-center text-gray-500 font-mono text-xs">
            No trade execution events yet.
          </div>
        ) : (
          <div className="space-y-2">
            {logs.map((log) => {
              const isBuy = log.action === 'BUY';
              return (
                <div
                  key={log.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between p-3 rounded-lg bg-[#111622] border border-[#1b2336] gap-2 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold ${
                      isBuy
                        ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                        : 'bg-red-500/15 text-red-400 border border-red-500/30'
                    }`}>
                      {log.action}
                    </span>
                    <span className="font-mono font-bold text-white">{log.symbol}</span>
                    <span className="text-gray-400">•</span>
                    <span className="text-gray-300 font-mono">
                      {log.quantity} Qty @ ₹{log.price?.toFixed(2)}
                    </span>
                    <span className="text-gray-400 hidden md:inline">• {log.reason}</span>
                  </div>

                  <div className="flex items-center gap-3 font-mono text-[11px] text-gray-400 justify-end">
                    <span>{log.timestamp}</span>
                    {log.whatsapp_notified && (
                      <span className="flex items-center gap-1 text-emerald-400">
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Trade Alert Sent</span>
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
      )}

      {/* 5. Sleek Institutional Exit / Square-Off Confirmation Modal */}
      {exitTarget && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overscroll-contain">
          <div className="bg-[#0c101a] border border-[#20293d] rounded-2xl w-full max-w-md max-h-[92vh] overflow-y-auto overscroll-contain shadow-2xl p-4 sm:p-6">
            {/* Header */}
            <div className="flex items-center justify-between pb-3.5 border-b border-[#1b2336]">
              <div className="flex items-center gap-2.5">
                <span className="p-2 rounded-xl bg-rose-500/10 text-rose-400 border border-rose-500/20">
                  <LogOut className="w-4 h-4" />
                </span>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-base font-bold text-white tracking-tight">Confirm Position Square-Off</h3>
                    <span className="text-[10px] font-mono bg-[#161f30] text-gray-300 border border-[#24314c] px-2 py-0.5 rounded">
                      {exitTarget.symbol}
                    </span>
                  </div>
                  <p className="text-xs text-gray-400 font-mono mt-0.5">
                    Instant Market Order Execution • {exitTarget.product} Demat
                  </p>
                </div>
              </div>
              <button
                onClick={() => setExitTarget(null)}
                className="p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Body: Financial Breakdown */}
            <div className="mt-4 space-y-3.5 text-xs">
              {/* Settlement Card */}
              <div className="p-3.5 bg-[#121826] border border-[#1e273c] rounded-xl space-y-2.5">
                <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                  <div>
                    <span className="text-gray-400 block text-[10px] uppercase">Shares to Square-Off</span>
                    <strong className="text-white font-bold text-sm">{exitTarget.quantity} Shares</strong>
                  </div>
                  <div>
                    <span className="text-gray-400 block text-[10px] uppercase">Current Market LTP</span>
                    <strong className="text-white font-bold text-sm">₹{exitTarget.ltp?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
                  </div>
                  <div className="pt-2 border-t border-[#1b2336]">
                    <span className="text-gray-400 block text-[10px] uppercase">Original Buy Price</span>
                    <span className="text-gray-300 font-bold">₹{exitTarget.buyPrice?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
                  </div>
                  <div className="pt-2 border-t border-[#1b2336]">
                    <span className="text-gray-400 block text-[10px] uppercase">Total Proceeds</span>
                    <strong className="text-emerald-400 font-bold">₹{exitTarget.currentValue?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
                  </div>
                </div>
              </div>

              {/* Realized PnL Impact Card */}
              <div className={`p-3 rounded-xl border font-mono ${
                exitTarget.pnl >= 0
                  ? 'bg-emerald-950/20 border-emerald-500/30 text-emerald-300'
                  : 'bg-rose-950/20 border-rose-500/30 text-rose-300'
              }`}>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-gray-400 text-[10px] uppercase font-sans font-semibold">Realized PnL Impact:</span>
                  <strong className="text-sm font-bold font-mono">
                    {exitTarget.pnl > 0 ? '+' : ''}₹{exitTarget.pnl?.toLocaleString('en-IN', { minimumFractionDigits: 2 })} ({exitTarget.pnlPct > 0 ? '+' : ''}{exitTarget.pnlPct?.toFixed(2)}%)
                  </strong>
                </div>
                <span className="text-[10px] text-gray-400 block mt-1 leading-relaxed">
                  Funds will be instantly returned to Demat Available Cash and Auto-Trader surveillance will be deregistered.
                </span>
              </div>

              {/* Actions */}
              <div className="flex items-center gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setExitTarget(null)}
                  className="flex-1 py-2.5 px-4 rounded-xl bg-[#161d2d] hover:bg-[#20293d] text-gray-300 font-bold text-xs transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={isExiting}
                  onClick={handleConfirmExit}
                  className="flex-1 py-2.5 px-4 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-bold text-xs flex items-center justify-center gap-2 transition-colors shadow-lg cursor-pointer disabled:opacity-50"
                >
                  {isExiting ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Executing Sell...</span>
                    </>
                  ) : (
                    <>
                      <LogOut className="w-3.5 h-3.5" />
                      <span>Confirm Market Exit</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
