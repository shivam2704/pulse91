import React from 'react';
import { Activity, ShieldCheck, Wallet, RefreshCw, BarChart2, Bell, MessageSquare, Loader2, User, Sun, Moon, Sparkles, ChevronDown } from 'lucide-react';
import { formatHorizon } from '../utils/formatters';

export default function HeaderNavbar({
  market,
  demat,
  isLoadingDemat = false,
  whatsAppPhone,
  onOpenWhatsAppModal,
  onOpenDemat,
  onOpenConnectBroker,
  onOpenNiftyChart,
  onOpenIndexChart,
  currentUser,
  onOpenAuthModal,
  theme = 'dark',
  onToggleTheme,
  marketBrief,
  isBriefOpen,
  onToggleBrief
}) {
  const isMarketBullish = (market?.nifty_change_pct ?? 0) >= 0;
  const isSensexBullish = (market?.sensex_change_pct ?? 0) >= 0;
  const isVixUp = (market?.india_vix_change_pct ?? 0) >= 0;
  const isSandbox = demat?.mode === 'SANDBOX';

  return (
    <>
    <header className="bg-[#0b0f19] border-b border-[#1b2336] fixed top-0 left-0 right-0 z-40 h-[50px] px-2 sm:px-4 flex items-center select-none w-full max-w-full overflow-x-clip">
      <div className="w-full min-w-0 flex items-center justify-between gap-1.5 sm:gap-2">
        {/* Brand & Market Session Status */}
        <div className="flex items-center gap-1.5 sm:gap-3 shrink-0">
          <div className="flex items-center gap-1.5 sm:gap-2">
            <div className="w-6 h-6 sm:w-7 sm:h-7 rounded-lg bg-[#0d1422] border border-emerald-500/40 flex items-center justify-center shadow-sm shadow-emerald-500/10 shrink-0">
              <svg className="w-3.5 h-3.5 sm:w-4 sm:h-4" viewBox="0 0 64 64" fill="none" aria-hidden="true">
                <path d="M8 38H18L24 23L31 46L39 17L45 32H56" stroke="#34d399" strokeWidth="5.5" strokeLinecap="round" strokeLinejoin="round"/>
                <circle cx="56" cy="32" r="4" fill="#10b981"/>
              </svg>
            </div>
            <div className="flex items-center gap-1.5 whitespace-nowrap">
              <span className="font-bold text-xs sm:text-base text-white tracking-tight">PULSE91</span>
              <span className="hidden sm:inline-block text-[10px] font-semibold tracking-wider uppercase px-1.5 py-0.5 rounded bg-[#1e2638] text-gray-400">
                Quant
              </span>
            </div>
          </div>

          <div className="hidden sm:flex items-center gap-2 pl-2.5 border-l border-[#1f2738] text-xs whitespace-nowrap">
            {market ? (
              <>
                <span className={`w-2 h-2 rounded-full shrink-0 ${
                  market.is_market_open ? 'bg-emerald-400 animate-pulse' : 'bg-red-500'
                }`}></span>
                <span className={`font-medium ${market.is_market_open ? 'text-emerald-400' : 'text-gray-400'}`}>
                  {market.is_market_open ? 'NSE LIVE' : 'NSE CLOSED'}
                </span>
                <span className="hidden 2xl:inline text-gray-600">|</span>
                <span className="hidden 2xl:inline font-mono text-gray-400 text-[11px]">
                  {market.is_market_open ? '09:15 - 15:30' : 'Last close 15:30'}
                </span>
              </>
            ) : (
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-gray-500 animate-pulse"></span>
                <span className="text-gray-400 font-mono text-[11px]">Connecting...</span>
              </div>
            )}
          </div>
        </div>

        {/* Live Index Tickers (Middle) */}
        <div className="hidden xl:flex flex-1 min-w-0 items-center justify-center gap-1 min-[1400px]:gap-1.5 2xl:gap-2 text-xs whitespace-nowrap overflow-hidden px-1">
          <button
            type="button"
            onClick={onOpenNiftyChart}
            title="Click to view NIFTY 50 Benchmark Interactive Candlestick Chart"
            className="flex items-center gap-1.5 bg-[#121824] hover:bg-[#151f33] px-2 py-1 2xl:px-2.5 2xl:py-1.5 rounded-lg border border-[#1e2638] hover:border-emerald-500/50 transition-all cursor-pointer group text-left shadow-sm shrink-0"
          >
            <div className="flex items-center gap-1.5">
              <BarChart2 className="hidden 2xl:block w-3.5 h-3.5 text-gray-400 group-hover:text-emerald-400 transition-colors" />
              <span className="text-gray-400 group-hover:text-gray-200 font-semibold text-[11px] transition-colors">NIFTY 50</span>
            </div>
            {market?.nifty_50 ? (
              <>
                <span className="font-mono font-bold text-white group-hover:text-emerald-300 transition-colors">
                  {Number(market.nifty_50).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </span>
                <span className={`font-mono font-medium ${isMarketBullish ? 'text-emerald-400' : 'text-red-400'}`}>
                  {isMarketBullish ? '+' : ''}{market.nifty_change_pct}%
                </span>
              </>
            ) : (
              <div className="w-20 h-4 bg-[#1b2336] rounded animate-pulse"></div>
            )}
          </button>

          {/* SENSEX Ticker Pill */}
          <button
            type="button"
            onClick={() => (onOpenIndexChart ? onOpenIndexChart('SENSEX') : onOpenNiftyChart?.('SENSEX'))}
            title="Click to view BSE SENSEX Interactive Candlestick Chart"
            className="hidden min-[1340px]:flex items-center gap-1.5 bg-[#121824] hover:bg-[#151f33] px-2 py-1 2xl:px-2.5 2xl:py-1.5 rounded-lg border border-[#1e2638] hover:border-emerald-500/50 transition-all cursor-pointer group text-left shadow-sm shrink-0"
          >
            <div className="flex items-center gap-1.5">
              <BarChart2 className="hidden 2xl:block w-3.5 h-3.5 text-gray-400 group-hover:text-emerald-400 transition-colors" />
              <span className="text-gray-400 group-hover:text-gray-200 font-semibold text-[11px] transition-colors">SENSEX</span>
            </div>
            {market?.sensex_ltp != null ? (
              <>
                <span className="font-mono font-bold text-white group-hover:text-emerald-300 transition-colors">
                  {Number(market.sensex_ltp).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </span>
                {market.sensex_change_pct != null && (
                  <span className={`font-mono font-medium ${isSensexBullish ? 'text-emerald-400' : 'text-red-400'}`}>
                    {isSensexBullish ? '+' : ''}{market.sensex_change_pct}%
                  </span>
                )}
              </>
            ) : (
              <div className="w-16 h-4 bg-[#1b2336] rounded animate-pulse"></div>
            )}
          </button>

          {/* INDIA VIX Pill */}
          <button
            type="button"
            onClick={() => (onOpenIndexChart ? onOpenIndexChart('INDIA_VIX') : onOpenNiftyChart?.('INDIA_VIX'))}
            title="Click to view India VIX Chart (< 15: Calm, 15–20: Moderate, > 20: Elevated)"
            className="flex items-center gap-1.5 bg-[#121824] hover:bg-[#151f33] px-2 py-1 2xl:px-2.5 2xl:py-1.5 rounded-lg border border-[#1e2638] hover:border-emerald-500/50 transition-all cursor-pointer group text-left shadow-sm shrink-0"
          >
            <div className="flex items-center gap-1.5">
              <Activity className="hidden 2xl:block w-3.5 h-3.5 text-gray-400 group-hover:text-emerald-400 transition-colors" />
              <span className="text-gray-400 group-hover:text-gray-200 font-semibold text-[11px] transition-colors">VIX</span>
            </div>
            {market?.india_vix != null ? (
              <>
                <span className="font-mono font-bold text-white group-hover:text-emerald-300 transition-colors">
                  {Number(market.india_vix).toFixed(2)}
                </span>
                {market.india_vix_change_pct != null && (
                  <span className={`font-mono font-medium ${isVixUp ? 'text-emerald-400' : 'text-red-400'}`}>
                    {isVixUp ? '+' : ''}{market.india_vix_change_pct}%
                  </span>
                )}
              </>
            ) : (
              <div className="w-12 h-4 bg-[#1b2336] rounded animate-pulse"></div>
            )}
          </button>

          <div 
            className="hidden min-[1680px]:flex items-center gap-2 bg-[#121824] hover:bg-[#151f33] px-2.5 py-1.5 rounded-lg border border-[#1e2638] hover:border-emerald-500/30 transition-all cursor-help shrink-0"
            title={market?.fii_cr != null && market?.dii_cr != null ? `FII: ₹${Number(market.fii_cr).toLocaleString('en-IN')} Cr | DII: ₹${Number(market.dii_cr).toLocaleString('en-IN')} Cr` : 'Institutional Flow'}
          >
            <span className="text-gray-400 font-semibold text-[11px]">FII/DII</span>
            {market?.fii_dii_cr != null ? (
              <span className={`font-mono font-medium ${Number(market.fii_dii_cr) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                {Number(market.fii_dii_cr) >= 0 ? '+' : ''}{Number(market.fii_dii_cr).toLocaleString('en-IN', { maximumFractionDigits: 0 })} Cr
              </span>
            ) : (
              <div className="w-14 h-4 bg-[#1b2336] rounded animate-pulse"></div>
            )}
          </div>

          {/* Merged Compact AI Market Pulse Trigger */}
          {onToggleBrief && (
            <button
              type="button"
              onClick={onToggleBrief}
              title="Toggle AI Market Pulse & Macro Brief"
              className={`flex items-center gap-1.5 px-2 py-1 2xl:px-2.5 2xl:py-1.5 rounded-lg border text-[11px] transition-all cursor-pointer min-w-0 shrink ${
                isBriefOpen
                  ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300 font-semibold'
                  : 'bg-[#121824] hover:bg-[#151f33] border-[#1e2638] text-gray-300'
              }`}
            >
              <Sparkles className="w-3 h-3 text-blue-400 shrink-0" />
              <span className="font-semibold truncate">
                {formatHorizon(market?.regime_status || market?.regime || marketBrief?.regime_badge || 'Market Pulse')}
              </span>
              {market?.advances != null && market?.declines != null && (market.advances > 0 || market.declines > 0) && (
                <span className="hidden min-[1620px]:inline font-mono text-[10px] text-gray-400 pl-1 border-l border-[#222d42] shrink-0">
                  <span className="text-emerald-400">{market.advances}↑</span>/<span className="text-red-400">{market.declines}↓</span>
                </span>
              )}
              <ChevronDown className={`w-3 h-3 text-gray-400 transition-transform shrink-0 ${isBriefOpen ? 'rotate-180' : ''}`} />
            </button>
          )}
        </div>

        {/* Right Section: Theme, Alerts, Demat, Mode & User Authentication */}
        <div className="flex items-center gap-1 sm:gap-2 shrink-0 whitespace-nowrap ml-auto">
          {/* Theme Toggle */}
          {onToggleTheme && (
            <button
              type="button"
              onClick={onToggleTheme}
              title={theme === 'light' ? 'Switch to Night Terminal (Dark)' : 'Switch to Daylight Desk (Light)'}
              aria-label="Toggle color theme"
              className="flex items-center justify-center p-1.5 rounded-lg border bg-[#121824] hover:bg-[#1a2336] border-[#1e2638] text-gray-300 hover:text-white transition-all cursor-pointer shrink-0"
            >
              {theme === 'light' ? (
                <Moon className="w-3.5 h-3.5 text-indigo-500" />
              ) : (
                <Sun className="w-3.5 h-3.5 text-amber-400" />
              )}
            </button>
          )}

          {/* Alerts Link */}
          <button
            onClick={onOpenWhatsAppModal}
            className={`flex items-center gap-1.5 px-2 sm:px-2.5 py-1.5 rounded-lg border text-xs font-mono transition-all whitespace-nowrap shrink-0 ${
              whatsAppPhone
                ? 'bg-emerald-500/10 hover:bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                : 'bg-[#121824] hover:bg-[#1a2336] border-[#1e2638] text-gray-400 hover:text-white'
            }`}
            title="Configure Trade Alerts"
          >
            <MessageSquare className={`w-3.5 h-3.5 ${whatsAppPhone ? 'text-emerald-400' : 'text-gray-400'}`} />
            <span className="hidden 2xl:inline">
              Alerts
            </span>
          </button>

          {/* Sandbox / Live Mode Switcher */}
          {demat && !isLoadingDemat ? (
            <button
              onClick={() => onOpenConnectBroker?.()}
              aria-label={isSandbox ? 'Sandbox Mode — Click to connect live broker' : 'Live Demat Connected'}
              className={`flex items-center gap-1 sm:gap-1.5 px-1.5 sm:px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                isSandbox
                  ? 'bg-amber-500/10 border-amber-500/40 text-amber-400 hover:bg-amber-500/20'
                  : 'bg-emerald-500/10 border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/20'
              }`}
              title={isSandbox ? 'Sandbox Paper Mode (Virtual Capital) — Click to switch or connect a live SEBI broker' : 'Live Demat Connected — Click to manage'}
            >
              <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
              <span className="hidden sm:inline">{isSandbox ? 'Sandbox' : `Live (${demat.broker || 'Groww'})`}</span>
            </button>
          ) : (
            <div className="flex items-center gap-1.5 px-2.5 py-1.5 h-7 bg-[#121824] border border-[#1e2638] rounded-lg text-[11px] font-mono text-gray-400 whitespace-nowrap shrink-0">
              <Loader2 className="w-3 h-3 animate-spin text-blue-400 shrink-0" />
              <span className="hidden sm:inline">Broker...</span>
            </div>
          )}

          {/* Demat Portfolio Pill */}
          {demat && !isLoadingDemat ? (
            <button
              onClick={onOpenDemat}
              className="flex items-center gap-1 sm:gap-2 bg-[#141a29] hover:bg-[#1a2336] border border-[#222b40] px-1.5 sm:px-2.5 py-1.5 rounded-lg text-xs transition-colors whitespace-nowrap shrink-0 cursor-pointer"
              title={`Net Worth: ₹${Number(demat.account_net_worth || demat.net_worth || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} | Available Cash: ₹${Number(demat.available_cash || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} | Invested: ₹${Number(demat.invested_value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} — Click for full breakdown`}
            >
              <Wallet className="w-3.5 h-3.5 text-gray-400 shrink-0" />
              <div className="flex items-center gap-1 font-mono">
                <span className="text-[11px] text-gray-400 hidden sm:inline">Demat:</span>
                <span className="font-bold text-white text-[11px] sm:text-xs">
                  ₹{Math.round(demat.account_net_worth || demat.net_worth || 0).toLocaleString('en-IN')}
                </span>
                <span className={`hidden 2xl:inline text-[11px] font-medium ${
                  (demat.total_unrealized_pnl || demat.unrealized_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-red-400'
                }`}>
                  ({(demat.total_unrealized_pnl || demat.unrealized_pnl || 0) >= 0 ? '+' : ''}₹{Math.round(demat.total_unrealized_pnl || demat.unrealized_pnl || 0).toLocaleString('en-IN')})
                </span>
              </div>
            </button>
          ) : (
            <div className="flex items-center gap-1.5 px-2.5 py-1.5 h-7 bg-[#121824] border border-[#1e2638] rounded-lg text-[11px] font-mono text-gray-400 whitespace-nowrap shrink-0">
              <Loader2 className="w-3 h-3 animate-spin text-blue-400 shrink-0" />
              <span className="hidden sm:inline">Demat...</span>
            </div>
          )}

          {/* User Authentication Pill */}
          <button
            onClick={onOpenAuthModal}
            aria-label={currentUser ? `Signed in as ${currentUser.email}` : 'Sign In'}
            className={`p91-interactive flex items-center gap-1 sm:gap-1.5 px-2 sm:px-3 py-1.5 rounded-lg border text-xs transition-all whitespace-nowrap shrink-0 cursor-pointer ${
              currentUser
                ? 'bg-emerald-500/10 hover:bg-emerald-500/20 border-emerald-500/40 text-emerald-300 font-mono'
                : 'bg-emerald-600 hover:bg-emerald-500 border-emerald-500 text-white font-semibold shadow-sm'
            }`}
            title={currentUser ? `Signed in as ${currentUser.email}` : 'Sign in to sync your portfolio'}
          >
            {currentUser ? (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
                <User className="w-3.5 h-3.5 text-emerald-400" />
                <span className="hidden sm:inline max-w-[90px] truncate">{currentUser.email?.split('@')[0]}</span>
              </>
            ) : (
              <>
                <User className="w-3.5 h-3.5 shrink-0" />
                <span className="hidden sm:inline">Sign In</span>
              </>
            )}
          </button>
        </div>
      </div>
    </header>
    <div className="h-[50px] shrink-0" aria-hidden="true" />
    </>
  );
}
