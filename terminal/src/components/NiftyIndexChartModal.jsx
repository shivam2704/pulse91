import React, { useEffect } from 'react';
import { X, TrendingUp, BarChart2, ShieldCheck } from 'lucide-react';
import StockCandleChart from './StockCandleChart';
import { formatHorizon } from '../utils/formatters';
import InfoTooltip from './InfoTooltip';

const INDEX_MODAL_META = {
  NIFTY_50: {
    title: 'NIFTY 50',
    badge: 'Benchmark Index · NSE',
    subtitle: 'National Stock Exchange · Top 50 Large-Cap Blue Chips',
    feedLabel: 'Official Exchange Data (^NSEI)',
    prefix: '₹',
  },
  SENSEX: {
    title: 'BSE SENSEX',
    badge: 'Benchmark Index · BSE',
    subtitle: 'Bombay Stock Exchange · Top 30 Blue-Chip Companies',
    feedLabel: 'Official Exchange Data (^BSESN)',
    prefix: '₹',
  },
  INDIA_VIX: {
    title: 'INDIA VIX',
    badge: 'Volatility Index · NSE',
    subtitle: '30-Day Expected Annualized Market Volatility (< 15 Calm · > 20 Elevated)',
    feedLabel: 'Official Exchange Data (^INDIAVIX)',
    prefix: '',
  },
};

export default function NiftyIndexChartModal({ isOpen, onClose, market, indexKey = 'NIFTY_50' }) {
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    if (isOpen) {
      window.addEventListener('keydown', handleKeyDown);
    }
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const meta = INDEX_MODAL_META[indexKey] || INDEX_MODAL_META.NIFTY_50;
  const ltp =
    indexKey === 'SENSEX'
      ? market?.sensex_ltp || 0
      : indexKey === 'INDIA_VIX'
        ? market?.india_vix || 0
        : market?.nifty_50 || 0;
  const changePct =
    indexKey === 'SENSEX'
      ? market?.sensex_change_pct ?? 0
      : indexKey === 'INDIA_VIX'
        ? market?.india_vix_change_pct ?? 0
        : market?.nifty_change_pct ?? 0;
  const isBullish = changePct >= 0;

  return (
    <div 
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto overscroll-contain"
      onClick={onClose}
    >
      <div 
        className="relative w-full max-w-5xl max-h-[92vh] overflow-y-auto overscroll-contain bg-[#0d131f] border border-[#1e293b] rounded-2xl shadow-2xl flex flex-col my-auto"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="px-3.5 py-3 sm:px-5 sm:py-4 border-b border-[#1b2336] bg-[#090d16] flex flex-wrap items-center justify-between gap-3 sm:gap-4">
          <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
              <TrendingUp className="w-4 h-4 sm:w-5 sm:h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                <h2 className="text-base sm:text-lg font-bold text-white tracking-tight">{meta.title}</h2>
                <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-[#1e2638] text-gray-400 border border-[#2b354d]">
                  {meta.badge}
                </span>
                <span className={`text-[10px] font-semibold px-2 py-0.5 rounded ${
                  market?.is_market_open
                    ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
                    : 'bg-red-500/10 text-red-400 border border-red-500/30'
                }`}>
                  {market?.is_market_open ? 'NSE LIVE' : 'NSE CLOSED'}
                </span>
              </div>
              <p className="text-xs text-gray-400 mt-0.5">
                {meta.subtitle}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            {/* Price & Change Pill */}
            <div className="text-right">
              <div className="font-mono text-xl font-bold text-white">
                {meta.prefix}{Number(ltp).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              <div className={`font-mono text-xs font-semibold ${isBullish ? 'text-emerald-400' : 'text-red-400'}`}>
                {isBullish ? '+' : ''}{changePct}%
              </div>
            </div>

            <button
              onClick={onClose}
              className="p-2 rounded-xl text-gray-400 hover:text-white bg-[#141a29] hover:bg-[#1e273d] border border-[#222b40] transition-colors"
              title="Close (Esc)"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Quant Index Metrics Ribbon */}
        <div className="px-3.5 py-2 sm:px-5 sm:py-2.5 bg-[#0b0f19] border-b border-[#1b2336] flex flex-wrap items-center justify-between gap-2 sm:gap-3 text-xs">
          {indexKey === 'NIFTY_50' ? (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 sm:gap-4 text-gray-400">
              <div>
                <span className="text-gray-500 text-[11px] mr-1">20-EMA:</span>
                <span className="font-mono font-medium text-amber-400">
                  {market?.nifty_20_ema != null ? `₹${Number(market.nifty_20_ema).toLocaleString('en-IN', { minimumFractionDigits: 2 })}` : '—'}
                </span>
              </div>
              <div className="sm:border-l sm:border-[#1e2638] sm:pl-3">
                <span className="text-gray-500 text-[11px] mr-1">50-EMA:</span>
                <span className="font-mono font-medium text-sky-400">
                  {market?.nifty_50_ema != null ? `₹${Number(market.nifty_50_ema).toLocaleString('en-IN', { minimumFractionDigits: 2 })}` : '—'}
                </span>
              </div>
              <div className="sm:border-l sm:border-[#1e2638] sm:pl-3 inline-flex items-center gap-1">
                <span className="text-gray-500 text-[11px]">ADX (14):</span>
                <span className="font-mono font-medium text-emerald-400">
                  {market?.adx_14 ?? '—'}
                </span>
                <InfoTooltip side="bottom" text="Average Directional Index (14): above 25 signals a strong directional trend; below 20 signals sideways range." />
              </div>
              <div className="sm:border-l sm:border-[#1e2638] sm:pl-3">
                <span className="text-gray-500 text-[11px] mr-1">Regime:</span>
                <span className="font-mono font-semibold text-white">
                  {formatHorizon(market?.regime_status || market?.regime || 'BULLISH_TRENDING')}
                </span>
              </div>
            </div>
          ) : (
            <div className="text-gray-400">
              <span>Market Regime: </span>
              <span className="font-mono font-semibold text-white">
                {formatHorizon(market?.regime_status || market?.regime || 'BULLISH_TRENDING')}
              </span>
            </div>
          )}
          <div className="text-[11px] text-gray-500 font-mono hidden md:block">
            {meta.feedLabel}
          </div>
        </div>

        {/* Candlestick & Volume Chart Body */}
        <div className="p-2.5 sm:p-5 bg-[#090d16]">
          <StockCandleChart
            symbol={indexKey}
            ltp={ltp}
          />
        </div>

        {/* Modal Footer Note */}
        <div className="px-3.5 py-2.5 sm:px-5 sm:py-3 border-t border-[#1b2336] bg-[#0b0f19] flex flex-wrap items-center justify-between gap-2 text-[11px] text-gray-500">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
            <span>Multi-timeframe OHLCV with 20/50/200 Moving Averages and Volume Analysis.</span>
          </div>
          <span className="font-mono hidden sm:inline">Press ESC to exit</span>
        </div>
      </div>
    </div>
  );
}
