import React, { useEffect, useRef, useState } from 'react';
import { createChart, ColorType, CandlestickSeries, HistogramSeries, LineSeries } from 'lightweight-charts';
import { BarChart2, RefreshCw, Eye, EyeOff, RotateCcw, BookOpen, ZoomIn, ZoomOut } from 'lucide-react';
import { apiUrl } from '../services/api';

export default function StockCandleChart({ symbol, ltp, tradePlan, vcpData, showOrderBook, onToggleOrderBook }) {
  const chartContainerRef = useRef(null);
  const chartRef = useRef(null);
  const candleSeriesRef = useRef(null);
  const volumeSeriesRef = useRef(null);
  const ma20SeriesRef = useRef(null);
  const ma50SeriesRef = useRef(null);
  const ma200SeriesRef = useRef(null);
  const vwapSeriesRef = useRef(null);
  const rsiSeriesRef = useRef(null);
  const priceLinesRef = useRef([]);
  const initialFitDoneRef = useRef(false);
  const overlayLevelsRef = useRef({ pivotBuy: null, target1: null, stopLoss: null, showOverlays: true });

  const [candles, setCandles] = useState([]);
  const [timeframe, setTimeframe] = useState('D');
  const [loading, setLoading] = useState(false);
  const [hoverData, setHoverData] = useState(null);
  const [showOverlays, setShowOverlays] = useState(true);
  const [showVwap, setShowVwap] = useState(false);
  const [showRsi, setShowRsi] = useState(false);

  // 1. Fetch candle data whenever symbol or timeframe changes (loads full 1-year history: 250 daily bars)
  useEffect(() => {
    if (!symbol) return;
    initialFitDoneRef.current = false; // Reset fit lock on symbol or timeframe switch
    setCandles([]); // Clear stale candles so initial fit waits for the new symbol/timeframe data
    const controller = new AbortController();
    let isMounted = true;
    setLoading(true);

    fetch(apiUrl(`/api/v1/scan/candles/${symbol}?timeframe=${timeframe}`), { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then((data) => {
        if (isMounted && data.success && data.candles) {
          setCandles(data.candles);
        }
      })
      .catch((err) => {
        if (err.name !== 'AbortError') console.warn('Candle fetch error:', err);
      })
      .finally(() => {
        if (isMounted) setLoading(false);
      });

    return () => {
      isMounted = false;
      controller.abort();
    };
  }, [symbol, timeframe]);

  // 2. Initialize Lightweight Chart ONCE per symbol lifecycle (NEVER destroy on state/prop updates!)
  useEffect(() => {
    if (!chartContainerRef.current) return;

    const container = chartContainerRef.current;

    // Remove any previous instance cleanly
    if (chartRef.current) {
      try {
        chartRef.current.remove();
      } catch (e) {}
      chartRef.current = null;
    }

    try {
      const getChartThemeOptions = () => {
        const isLight = document.documentElement.getAttribute('data-theme') === 'light';
        return {
          layout: {
            background: { type: ColorType.Solid, color: isLight ? '#EEF2F8' : '#0b1120' },
            textColor: isLight ? '#334155' : '#94a3b8',
            fontSize: 11,
            fontFamily: 'JetBrains Mono, monospace, -apple-system'
          },
          grid: {
            vertLines: { color: isLight ? 'rgba(148, 163, 184, 0.30)' : 'rgba(51, 65, 85, 0.35)', style: 1 },
            horzLines: { color: isLight ? 'rgba(148, 163, 184, 0.30)' : 'rgba(51, 65, 85, 0.35)', style: 1 }
          },
          timeScale: {
            borderColor: isLight ? '#cbd5e1' : '#1e293b',
            timeVisible: true,
            secondsVisible: false,
            rightOffset: 10
          },
          rightPriceScale: {
            borderColor: isLight ? '#cbd5e1' : '#1e293b',
            autoScale: true,
            scaleMargins: {
              top: 0.08,
              bottom: 0.22 // Leave bottom 22% empty for volume subpanel
            }
          }
        };
      };

      const chartOpts = getChartThemeOptions();
      const chart = createChart(container, {
        ...chartOpts,
        crosshair: {
          vertLine: { color: '#38bdf8', width: 1, style: 2, labelBackgroundColor: '#0284c7' },
          horzLine: { color: '#38bdf8', width: 1, style: 2, labelBackgroundColor: '#0284c7' }
        },
        width: container.clientWidth || 340,
        height: typeof window !== 'undefined' && window.innerWidth < 640 ? 270 : 380
      });

      chartRef.current = chart;

      // Candlestick Series
      const candleSeries = chart.addSeries(CandlestickSeries, {
        upColor: '#10b981',
        downColor: '#ef4444',
        borderUpColor: '#10b981',
        borderDownColor: '#ef4444',
        wickUpColor: '#10b981',
        wickDownColor: '#ef4444',
        autoscaleInfoProvider: (original) => {
          const res = original();
          const { pivotBuy, target1, stopLoss, showOverlays: overlaysOn } = overlayLevelsRef.current;
          if (!res || !res.priceRange || !overlaysOn) return res;
          const levels = [pivotBuy, target1, stopLoss].filter((v) => typeof v === 'number' && Number.isFinite(v));
          if (levels.length === 0) return res;
          return {
            ...res,
            priceRange: {
              minValue: Math.min(res.priceRange.minValue, ...levels),
              maxValue: Math.max(res.priceRange.maxValue, ...levels)
            }
          };
        }
      });
      candleSeriesRef.current = candleSeries;

      // Volume Series (Confined strictly to bottom 18% with hidden scale)
      const volumeSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: 'volume' },
        priceScaleId: 'volume_scale'
      });
      chart.priceScale('volume_scale').applyOptions({
        visible: false,
        scaleMargins: {
          top: 0.82,
          bottom: 0
        }
      });
      volumeSeriesRef.current = volumeSeries;

      // Moving Average Series (Clean curves without cluttering right price axis)
      const ma20Series = chart.addSeries(LineSeries, {
        color: '#f59e0b',
        lineWidth: 1.5,
        lastValueVisible: false,
        priceLineVisible: false
      });
      ma20SeriesRef.current = ma20Series;

      const ma50Series = chart.addSeries(LineSeries, {
        color: '#38bdf8',
        lineWidth: 1.5,
        lastValueVisible: false,
        priceLineVisible: false
      });
      ma50SeriesRef.current = ma50Series;

      const ma200Series = chart.addSeries(LineSeries, {
        color: '#a855f7',
        lineWidth: 1.5,
        lastValueVisible: false,
        priceLineVisible: false
      });
      ma200SeriesRef.current = ma200Series;

      // Optional VWAP Series (Pink curve on price scale)
      const vwapSeries = chart.addSeries(LineSeries, {
        color: '#ec4899',
        lineWidth: 1.5,
        lastValueVisible: false,
        priceLineVisible: false
      });
      vwapSeriesRef.current = vwapSeries;

      // Optional RSI (14) Oscillator pinned cleanly to bottom 18% subpanel
      const rsiSeries = chart.addSeries(LineSeries, {
        color: '#818cf8',
        lineWidth: 1.5,
        priceScaleId: 'rsi_scale',
        lastValueVisible: false,
        priceLineVisible: false
      });
      chart.priceScale('rsi_scale').applyOptions({
        visible: false,
        scaleMargins: {
          top: 0.82,
          bottom: 0.02
        }
      });
      rsiSeriesRef.current = rsiSeries;

      // Crosshair Hover Listener
      chart.subscribeCrosshairMove((param) => {
        if (!param || !param.time || !param.seriesData) {
          setHoverData(null);
          return;
        }
        const data = param.seriesData.get(candleSeries);
        const vol = param.seriesData.get(volumeSeries);
        if (data) {
          setHoverData({
            time: param.time,
            open: data.open,
            high: data.high,
            low: data.low,
            close: data.close,
            volume: vol ? vol.value : null
          });
        }
      });

      const handleResize = () => {
        if (chartRef.current && container) {
          chartRef.current.applyOptions({
            width: container.clientWidth,
            height: typeof window !== 'undefined' && window.innerWidth < 640 ? 270 : 380
          });
        }
      };
      window.addEventListener('resize', handleResize);

      let resizeObserver = null;
      if (typeof ResizeObserver !== 'undefined') {
        resizeObserver = new ResizeObserver(() => {
          handleResize();
        });
        resizeObserver.observe(container);
      }

      let themeObserver = null;
      if (typeof MutationObserver !== 'undefined') {
        themeObserver = new MutationObserver(() => {
          if (chartRef.current) {
            chartRef.current.applyOptions(getChartThemeOptions());
          }
        });
        themeObserver.observe(document.documentElement, {
          attributes: true,
          attributeFilter: ['data-theme']
        });
      }

      return () => {
        window.removeEventListener('resize', handleResize);
        if (resizeObserver) resizeObserver.disconnect();
        if (themeObserver) themeObserver.disconnect();
        if (chartRef.current) {
          try {
            chartRef.current.remove();
          } catch (e) {}
          chartRef.current = null;
        }
      };
    } catch (err) {
      console.error('Chart initialization error:', err);
    }
  }, [symbol]); // Only re-instantiate when the selected stock symbol changes!

  // 3. Update Candle and Volume Data without wiping zoom / scroll positions
  useEffect(() => {
    if (!candleSeriesRef.current || !volumeSeriesRef.current || candles.length === 0) return;

    const sorted = [...candles].sort((a, b) => a.time - b.time);
    const formattedCandles = sorted.map((c) => ({
      time: c.time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close
    }));

    const formattedVolumes = sorted.map((c) => ({
      time: c.time,
      value: c.volume,
      color: c.close >= c.open ? 'rgba(16, 185, 129, 0.35)' : 'rgba(239, 68, 68, 0.35)'
    }));

    candleSeriesRef.current.setData(formattedCandles);
    volumeSeriesRef.current.setData(formattedVolumes);

    // 20-DMA (Orange) - full span from Day 1
    if (ma20SeriesRef.current) {
      const ma20Data = sorted
        .filter((c) => c.ma20 != null)
        .map((c) => ({ time: c.time, value: c.ma20 }));
      if (ma20Data.length > 0) {
        ma20SeriesRef.current.setData(ma20Data);
      } else if (formattedCandles.length >= 20) {
        const fallback = [];
        for (let i = 19; i < formattedCandles.length; i++) {
          const slice = formattedCandles.slice(i - 19, i + 1);
          const avg = slice.reduce((acc, curr) => acc + curr.close, 0) / 20;
          fallback.push({ time: formattedCandles[i].time, value: Number(avg.toFixed(2)) });
        }
        ma20SeriesRef.current.setData(fallback);
      }
    }

    // 50-DMA (Cyan) - full span from Day 1
    if (ma50SeriesRef.current) {
      const ma50Data = sorted
        .filter((c) => c.ma50 != null)
        .map((c) => ({ time: c.time, value: c.ma50 }));
      if (ma50Data.length > 0) {
        ma50SeriesRef.current.setData(ma50Data);
      } else if (formattedCandles.length >= 50) {
        const fallback = [];
        for (let i = 49; i < formattedCandles.length; i++) {
          const slice = formattedCandles.slice(i - 49, i + 1);
          const avg = slice.reduce((acc, curr) => acc + curr.close, 0) / 50;
          fallback.push({ time: formattedCandles[i].time, value: Number(avg.toFixed(2)) });
        }
        ma50SeriesRef.current.setData(fallback);
      }
    }

    // 200-DMA (Purple) - shown on Daily/Intraday; hidden on Weekly so 4-year average doesn't squish candles
    if (ma200SeriesRef.current) {
      if (timeframe === 'W') {
        ma200SeriesRef.current.setData([]);
      } else {
        const ma200Data = sorted
          .filter((c) => c.ma200 != null && c.ma200 > (c.close * 0.4))
          .map((c) => ({ time: c.time, value: c.ma200 }));
        if (ma200Data.length > 0) {
          ma200SeriesRef.current.setData(ma200Data);
        } else {
          ma200SeriesRef.current.setData([]);
        }
      }
    }

    // Set initial visible range to the latest ~80 bars + 8-bar right buffer so the immediate pivot is crisp and detailed,
    // while providing full historical scrollback!
    if (chartRef.current && !initialFitDoneRef.current && formattedCandles.length > 0) {
      const total = formattedCandles.length;
      const visibleCount = Math.min(80, total);
      chartRef.current.timeScale().setVisibleLogicalRange({
        from: Math.max(0, total - visibleCount),
        to: total + 8
      });
      initialFitDoneRef.current = true;
    }
  }, [candles]);

  // 3b. Optional VWAP & RSI (14) computation
  useEffect(() => {
    if (!candles || candles.length === 0) return;
    const sorted = [...candles].sort((a, b) => a.time - b.time);

    if (vwapSeriesRef.current) {
      if (!showVwap) {
        vwapSeriesRef.current.setData([]);
      } else {
        let cumPV = 0;
        let cumVol = 0;
        let lastDayKey = '';
        const isIntraday = ['1m', '3m', '5m', '15m', '1H'].includes(timeframe);
        const vwapData = [];
        for (const c of sorted) {
          if (isIntraday) {
            const d = new Date(c.time * 1000);
            const dayKey = `${d.getUTCFullYear()}-${d.getUTCMonth()}-${d.getUTCDate()}`;
            if (dayKey !== lastDayKey) {
              cumPV = 0;
              cumVol = 0;
              lastDayKey = dayKey;
            }
          }
          const tp = (c.high + c.low + c.close) / 3;
          const vol = c.volume || 1;
          cumPV += tp * vol;
          cumVol += vol;
          vwapData.push({ time: c.time, value: Number((cumPV / Math.max(1, cumVol)).toFixed(2)) });
        }
        vwapSeriesRef.current.setData(vwapData);
      }
    }

    if (rsiSeriesRef.current) {
      if (!showRsi || sorted.length < 15) {
        rsiSeriesRef.current.setData([]);
      } else {
        const period = 14;
        const rsiData = [];
        let gainSum = 0;
        let lossSum = 0;
        for (let i = 1; i <= period; i++) {
          const diff = sorted[i].close - sorted[i - 1].close;
          if (diff >= 0) gainSum += diff;
          else lossSum += Math.abs(diff);
        }
        let avgGain = gainSum / period;
        let avgLoss = lossSum / period;
        const firstRs = avgLoss === 0 ? 100 : avgGain / avgLoss;
        rsiData.push({ time: sorted[period].time, value: Number((100 - 100 / (1 + firstRs)).toFixed(2)) });

        for (let i = period + 1; i < sorted.length; i++) {
          const diff = sorted[i].close - sorted[i - 1].close;
          const gain = diff > 0 ? diff : 0;
          const loss = diff < 0 ? Math.abs(diff) : 0;
          avgGain = (avgGain * (period - 1) + gain) / period;
          avgLoss = (avgLoss * (period - 1) + loss) / period;
          const rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
          rsiData.push({ time: sorted[i].time, value: Number((100 - 100 / (1 + rs)).toFixed(2)) });
        }
        rsiSeriesRef.current.setData(rsiData);
      }
    }
  }, [candles, showVwap, showRsi, timeframe]);

  // 4. Update Price Lines (Pivot, T1, SL) dynamically with explicit % badges
  const pivotBuy = vcpData?.pivot_buy_point;
  const target1 = tradePlan?.target_1_price || tradePlan?.target_1;
  const target2 = tradePlan?.target_2_price || tradePlan?.target_2;
  const stopLoss = tradePlan?.stop_loss_price;

  useEffect(() => {
    overlayLevelsRef.current = { pivotBuy, target1, stopLoss, showOverlays };
    if (!candleSeriesRef.current) return;
    const series = candleSeriesRef.current;

    // Clear existing price lines
    priceLinesRef.current.forEach((line) => {
      try {
        series.removePriceLine(line);
      } catch (e) {}
    });
    priceLinesRef.current = [];

    if (!showOverlays) return;

    const basePrice = ltp || (candles.length > 0 ? candles[candles.length - 1].close : null);

    // Pivot Line
    if (pivotBuy) {
      const line = series.createPriceLine({
        price: pivotBuy,
        color: '#06b6d4',
        lineWidth: 1.5,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'PIVOT'
      });
      priceLinesRef.current.push(line);
    }

    // Target 1 Line
    if (target1) {
      const line = series.createPriceLine({
        price: target1,
        color: '#10b981',
        lineWidth: 1,
        lineStyle: 1,
        axisLabelVisible: true,
        title: 'T1'
      });
      priceLinesRef.current.push(line);
    }

    // Stop Loss Line
    if (stopLoss) {
      const line = series.createPriceLine({
        price: stopLoss,
        color: '#ef4444',
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'SL'
      });
      priceLinesRef.current.push(line);
    }
  }, [showOverlays, pivotBuy, target1, stopLoss, ltp, candles]);

  const handleZoom = (factor) => {
    if (!chartRef.current || candles.length === 0) return;
    const timeScale = chartRef.current.timeScale();
    const range = timeScale.getVisibleLogicalRange();
    if (!range) return;
    const currentSpan = Math.max(1, range.to - range.from);
    const minSpan = Math.min(10, candles.length);
    const maxSpan = Math.max(candles.length + 12, 60);
    const nextSpan = Math.min(maxSpan, Math.max(minSpan, currentSpan * factor));
    // Anchor the right edge so zooming focuses cleanly on recent candles
    const nextTo = range.to;
    const nextFrom = nextTo - nextSpan;
    timeScale.setVisibleLogicalRange({ from: nextFrom, to: nextTo });
  };

  const handleResetZoom = () => {
    if (chartRef.current && candles.length > 0) {
      const total = candles.length;
      const visibleCount = Math.min(80, total);
      chartRef.current.timeScale().setVisibleLogicalRange({
        from: Math.max(0, total - visibleCount),
        to: total + 8
      });
    } else if (chartRef.current) {
      chartRef.current.timeScale().fitContent();
    }
  };

  const latestCandle = candles[candles.length - 1];
  const displayO = hoverData?.open ?? latestCandle?.open;
  const displayH = hoverData?.high ?? latestCandle?.high;
  const displayL = hoverData?.low ?? latestCandle?.low;
  const displayC = hoverData?.close ?? latestCandle?.close ?? ltp;
  const displayV = hoverData?.volume ?? latestCandle?.volume;

  return (
    <div className="bg-[#090d16] border border-[#1b2336] rounded-xl p-2.5 sm:p-4 my-3">
      {/* Top Bar: Row 1 (Title + OHLCV), Row 2 (Timeframe + Controls) */}
      <div className="flex flex-col gap-2.5 pb-3 border-b border-[#161f30]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 whitespace-nowrap">
            <BarChart2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span className="text-xs font-bold text-white tracking-wider uppercase">
              {symbol} Price & Volume
            </span>
          </div>

          {/* OHLCV Readout - Always visible, never clipped */}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-gray-400">
            <div>O: <span className="text-white">{displayO != null ? `₹${Number(displayO).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'}</span></div>
            <div>H: <span className="text-emerald-400">{displayH != null ? `₹${Number(displayH).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'}</span></div>
            <div>L: <span className="text-red-400">{displayL != null ? `₹${Number(displayL).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'}</span></div>
            <div>C: <span className="text-white font-bold">{displayC != null ? `₹${Number(displayC).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'}</span></div>
            {displayV != null && (
              <div>
                Vol: <span className="text-cyan-300 font-semibold">{displayV >= 100000 ? `${(displayV / 100000).toFixed(2)}L` : displayV.toLocaleString('en-IN')}</span>
              </div>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Timeframe Selector */}
          <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 overflow-x-auto no-scrollbar max-w-full">
            {['1m', '3m', '5m', '15m', '1H', 'D', 'W'].map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-2 py-0.5 text-[11px] font-mono rounded font-semibold transition-all cursor-pointer ${
                  timeframe === tf
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>

          {/* Toggle Overlays — only shown when stock has Pivot / Target / SL overlays */}
          {(tradePlan?.target_1 || tradePlan?.target_2 || tradePlan?.stop_loss_price || vcpData?.pivot_buy_point) && (
            <button
              onClick={() => setShowOverlays(!showOverlays)}
              className={`flex items-center gap-1 px-2 py-1 rounded text-[10px] font-semibold border transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                showOverlays
                  ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                  : 'bg-[#141a29] border-[#222b40] text-gray-500'
              }`}
              title="Toggle Quant Breakout Pivot and Target lines"
            >
              {showOverlays ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
              <span>{showOverlays ? 'Pivot & SL On' : 'Clean Price Only'}</span>
            </button>
          )}

          {/* Optional VWAP & RSI (14) Toggles */}
          <button
            type="button"
            onClick={() => setShowVwap((v) => !v)}
            className={`px-2 py-1 rounded text-[10px] font-mono font-semibold border transition-all whitespace-nowrap shrink-0 cursor-pointer ${
              showVwap
                ? 'bg-pink-500/15 border-pink-500/40 text-pink-300'
                : 'bg-[#141a29] hover:bg-[#1e273d] border-[#222b40] text-gray-400 hover:text-white'
            }`}
            title="Toggle Institutional VWAP line"
          >
            VWAP
          </button>
          <button
            type="button"
            onClick={() => setShowRsi((r) => !r)}
            className={`px-2 py-1 rounded text-[10px] font-mono font-semibold border transition-all whitespace-nowrap shrink-0 cursor-pointer ${
              showRsi
                ? 'bg-indigo-500/15 border-indigo-500/40 text-indigo-300'
                : 'bg-[#141a29] hover:bg-[#1e273d] border-[#222b40] text-gray-400 hover:text-white'
            }`}
            title="Toggle RSI (14) oscillator"
          >
            RSI (14)
          </button>

          {/* Zoom Controls (- / + / Reset) */}
          <div className="inline-flex items-center bg-[#141a29] border border-[#222b40] rounded-lg overflow-hidden shrink-0">
            <button
              type="button"
              onClick={() => handleZoom(1.4)}
              disabled={candles.length === 0}
              className="px-2 py-1 text-gray-400 hover:text-white hover:bg-[#1e273d] transition-colors disabled:opacity-40 cursor-pointer border-r border-[#222b40]"
              title="Zoom out"
              aria-label="Zoom out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => handleZoom(0.7)}
              disabled={candles.length === 0}
              className="px-2 py-1 text-gray-400 hover:text-white hover:bg-[#1e273d] transition-colors disabled:opacity-40 cursor-pointer border-r border-[#222b40]"
              title="Zoom in"
              aria-label="Zoom in"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={handleResetZoom}
              className="flex items-center gap-1 px-2 py-1 text-[10px] font-semibold text-gray-400 hover:text-white hover:bg-[#1e273d] transition-colors whitespace-nowrap cursor-pointer"
              title="Reset chart zoom"
              aria-label="Reset chart zoom"
            >
              <RotateCcw className="w-3 h-3" />
              <span className="hidden sm:inline">Reset</span>
            </button>
          </div>

          {/* Collapsible Orders & Market Depth Toggle */}
          {onToggleOrderBook && (
            <button
              type="button"
              onClick={onToggleOrderBook}
              className={`ml-auto flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] font-semibold border transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                showOrderBook
                  ? 'bg-blue-500/15 border-blue-500/50 text-blue-300 font-bold'
                  : 'bg-[#141a29] hover:bg-[#1e273d] border-[#222b40] text-gray-300 hover:text-white'
              }`}
              title="Expand or collapse Orders & Market Depth panel"
            >
              <BookOpen className="w-3 h-3" />
              <span>{showOrderBook ? 'Hide Orders & Depth' : 'Orders & Depth'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Chart Canvas */}
      <div className="relative w-full mt-3">
        {loading && (
          <div className="absolute inset-0 bg-[#090d16]/70 backdrop-blur-xs flex items-center justify-center z-10">
            <div className="flex items-center gap-2 text-xs text-emerald-400 font-mono">
              <RefreshCw className="w-4 h-4 animate-spin" />
              Loading chart...
            </div>
          </div>
        )}
        <div ref={chartContainerRef} className="w-full h-[270px] sm:h-[360px]" />
      </div>

      {/* Clean Legend */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 mt-2 border-t border-[#141b2b] text-[10px] text-gray-400">
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1">
            <span className="w-2 h-0.5 bg-[#f59e0b] rounded"></span> {timeframe === 'D' ? '20-DMA' : (timeframe === 'W' ? '20-WMA' : '20-SMA')}
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-0.5 bg-[#38bdf8] rounded"></span> {timeframe === 'D' ? '50-DMA' : (timeframe === 'W' ? '50-WMA' : '50-SMA')}
          </span>
          {timeframe !== 'W' && (
            <span className="flex items-center gap-1">
              <span className="w-2 h-0.5 bg-[#a855f7] rounded"></span> {timeframe === 'D' ? '200-DMA' : '200-SMA'}
            </span>
          )}
          <span className="flex items-center gap-1">
            <span className="w-2 h-0.5 bg-[#06b6d4] border-t border-dashed border-[#06b6d4]"></span> VCP Pivot
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-0.5 bg-[#10b981] border-t border-dotted border-[#10b981]"></span> Target 1
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-0.5 bg-[#f43f5e] border-t border-dashed border-[#f43f5e]"></span> Stop Loss
          </span>
          {showVwap && (
            <span className="flex items-center gap-1 text-pink-300">
              <span className="w-2 h-0.5 bg-[#ec4899] rounded"></span> VWAP
            </span>
          )}
          {showRsi && (
            <span className="flex items-center gap-1 text-indigo-300">
              <span className="w-2 h-0.5 bg-[#818cf8] rounded"></span> RSI (14)
            </span>
          )}
        </div>
        <span className="text-gray-500 font-mono">Volume pinned to subpanel • Zero price collision</span>
      </div>
    </div>
  );
}
