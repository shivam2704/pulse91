import React, { useState, useEffect, useCallback } from 'react';
import { BookOpen, Layers, Lock, RefreshCw, AlertCircle, TrendingUp, TrendingDown } from 'lucide-react';
import { api } from '../services/api';
import { formatINR } from '../utils/formatters';

function formatQty(val) {
  const n = Number(val || 0);
  if (n >= 10000000) return `${(n / 10000000).toFixed(2)}Cr`;
  if (n >= 100000) return `${(n / 100000).toFixed(2)}L`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}K`;
  return n.toLocaleString('en-IN');
}

export default function StockOrderBookPanel({ symbol, ltp, dematMode, brokerName, onExecuteOrder }) {
  const [activeTab, setActiveTab] = useState('ORDERS'); // 'ORDERS' | 'DEPTH'
  const [orders, setOrders] = useState([]);
  const [loadingOrders, setLoadingOrders] = useState(false);
  const [ordersError, setOrdersError] = useState(null);

  const [candles5m, setCandles5m] = useState([]);
  const [loadingPressure, setLoadingPressure] = useState(false);

  const [depthData, setDepthData] = useState(null);
  const [loadingDepth, setLoadingDepth] = useState(false);
  const [depthError, setDepthError] = useState(null);

  const isLiveDemat = dematMode === 'LIVE_DEMAT';

  const fetchOrders = useCallback(async (isCancelled = () => false) => {
    if (!symbol) return;
    setLoadingOrders(true);
    setOrdersError(null);
    try {
      const data = await api.trade.getHistory();
      if (isCancelled()) return;
      const allOrders = data?.orders || [];
      const filtered = allOrders.filter(
        (o) => String(o.symbol || '').toUpperCase() === String(symbol).toUpperCase()
      );
      setOrders(filtered);
    } catch (err) {
      if (!isCancelled()) setOrdersError(err?.message || 'Failed to load orders.');
    } finally {
      if (!isCancelled()) setLoadingOrders(false);
    }
  }, [symbol]);

  const fetchIntradayPressure = useCallback(async (isCancelled = () => false) => {
    if (!symbol) return;
    setLoadingPressure(true);
    try {
      const res = await api.scan.getCandles(symbol, '5m', 24);
      if (!isCancelled() && res?.candles) {
        setCandles5m(res.candles.slice(-24));
      }
    } catch {
      // Non-fatal
    } finally {
      if (!isCancelled()) setLoadingPressure(false);
    }
  }, [symbol]);

  const fetchDepth = useCallback(async (forceRefresh = false, isCancelled = () => false) => {
    if (!symbol) return;
    setLoadingDepth(true);
    setDepthError(null);
    try {
      const res = await api.demat.getDepth(symbol, forceRefresh);
      if (!isCancelled()) setDepthData(res);
    } catch (err) {
      if (!isCancelled()) setDepthError(err?.message || 'Failed to fetch market depth.');
    } finally {
      if (!isCancelled()) setLoadingDepth(false);
    }
  }, [symbol]);

  useEffect(() => {
    let cancelled = false;
    setDepthData(null);
    fetchOrders(() => cancelled);
    fetchIntradayPressure(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [symbol, fetchOrders, fetchIntradayPressure]);

  // Fetch broker-aware Market Depth only when DEPTH tab is open
  useEffect(() => {
    if (activeTab !== 'DEPTH' || !symbol) return;
    let cancelled = false;
    fetchDepth(false, () => cancelled);
    return () => {
      cancelled = true;
    };
  }, [activeTab, symbol, dematMode, fetchDepth]);

  // Light 15s polling ONLY during live NSE hours with an active supported broker depth feed
  useEffect(() => {
    if (activeTab !== 'DEPTH' || !isLiveDemat || !depthData?.available || !depthData?.is_market_open) {
      return;
    }
    let cancelled = false;
    const timer = setInterval(() => {
      fetchDepth(false, () => cancelled);
    }, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [activeTab, isLiveDemat, depthData?.available, depthData?.is_market_open, fetchDepth]);

  // Compute real intraday buy vs sell candle volume pressure (zero simulated bid/ask numbers)
  let buyVol = 0;
  let sellVol = 0;
  for (const c of candles5m) {
    if (c.close >= c.open) buyVol += c.volume || 0;
    else sellVol += c.volume || 0;
  }
  const totalVol = buyVol + sellVol;
  const buyPct = totalVol > 0 ? Math.round((buyVol / totalVol) * 100) : 50;
  const sellPct = 100 - buyPct;

  const bids = depthData?.bids || [];
  const asks = depthData?.asks || [];
  const hasLevels = depthData?.available && (bids.length > 0 || asks.length > 0);
  const maxLevelQty = Math.max(
    1,
    ...bids.map((b) => Number(b.quantity || 0)),
    ...asks.map((a) => Number(a.quantity || 0))
  );
  const totBuy = Number(depthData?.tot_buy_qty || 0);
  const totSell = Number(depthData?.tot_sell_qty || 0);
  const totQueue = totBuy + totSell;
  const queueBuyPct = totQueue > 0 ? Math.round((totBuy / totQueue) * 100) : 50;
  const activeBrokerLabel = depthData?.broker || (isLiveDemat ? brokerName || 'Live Broker' : 'Sandbox');

  return (
    <div className="bg-[#090d16] border border-[#1b2336] rounded-xl p-3.5 my-3 flex flex-col h-[392px]">
      {/* Tab Switcher */}
      <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#1b2336]">
        <div className="flex items-center bg-[#131a29] border border-[#20293d] rounded-lg p-0.5 w-full">
          <button
            type="button"
            onClick={() => setActiveTab('ORDERS')}
            className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[11px] font-semibold transition-all cursor-pointer ${
              activeTab === 'ORDERS'
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Orders ({orders.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('DEPTH')}
            className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-md text-[11px] font-semibold transition-all cursor-pointer ${
              activeTab === 'DEPTH'
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>Market Depth</span>
          </button>
        </div>

        <button
          type="button"
          onClick={() => (activeTab === 'ORDERS' ? fetchOrders() : fetchDepth(true))}
          disabled={activeTab === 'ORDERS' ? loadingOrders : loadingDepth}
          title={activeTab === 'ORDERS' ? 'Refresh Orders' : 'Refresh Market Depth'}
          className="p-1.5 rounded-lg bg-[#131a29] hover:bg-[#1a2336] border border-[#20293d] text-gray-400 hover:text-white transition-colors shrink-0 cursor-pointer"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${
              (activeTab === 'ORDERS' ? loadingOrders : loadingDepth) ? 'animate-spin text-emerald-400' : ''
            }`}
          />
        </button>
      </div>

      {/* Tab Content */}
      {activeTab === 'ORDERS' ? (
        <div className="flex-1 overflow-y-auto mt-2.5 space-y-2 pr-0.5">
          {loadingOrders && orders.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center gap-2 text-gray-400 text-xs font-mono">
              <RefreshCw className="w-4 h-4 animate-spin text-emerald-400" />
              <span>Loading {symbol} orders...</span>
            </div>
          ) : ordersError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{ordersError}</span>
            </div>
          ) : orders.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center px-3">
              <BookOpen className="w-7 h-7 text-gray-600 mb-2" />
              <p className="text-xs text-gray-400 font-medium">
                No orders placed for <span className="text-white font-mono">{symbol}</span> yet.
              </p>
              <p className="text-[11px] text-gray-500 mt-1">
                Executed Sandbox & GTT orders for this ticker appear here in real time.
              </p>
              {onExecuteOrder && (
                <button
                  type="button"
                  onClick={onExecuteOrder}
                  className="mt-3 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition-colors cursor-pointer"
                >
                  Place {symbol} Order
                </button>
              )}
            </div>
          ) : (
            orders.map((ord) => {
              const isBuy = String(ord.side).toUpperCase() === 'BUY';
              return (
                <div
                  key={ord.order_id || ord.id}
                  className="bg-[#0f1524] border border-[#1b2438] rounded-lg p-2.5 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-bold ${
                          isBuy
                            ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                            : 'bg-red-500/15 text-red-400 border border-red-500/30'
                        }`}
                      >
                        {ord.side}
                      </span>
                      <span className="font-mono font-bold text-white">{ord.quantity} Qty</span>
                      <span className="text-[10px] font-mono text-gray-500">{ord.product}</span>
                    </div>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#161f32] text-gray-300 border border-[#232f48]">
                      {ord.status === 'AMO_EXECUTED' ? 'AMO Filled' : ord.status}
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-[11px] font-mono">
                    <span className="text-gray-400">Fill Price:</span>
                    <span className="text-white font-semibold">{formatINR(ord.price)}</span>
                  </div>

                  {(ord.target_price || ord.sl_price) && (
                    <div className="flex items-center justify-between text-[10px] font-mono pt-1 border-t border-[#182134]">
                      <span className="text-emerald-400">
                        T1: {ord.target_price ? formatINR(ord.target_price) : '—'}
                      </span>
                      <span className="text-red-400">
                        SL: {ord.sl_price ? formatINR(ord.sl_price) : '—'}
                      </span>
                    </div>
                  )}

                  <div className="text-[10px] text-gray-500 font-mono truncate">
                    {ord.created_at
                      ? new Date(ord.created_at).toLocaleString('en-IN', {
                          day: '2-digit',
                          month: 'short',
                          hour: '2-digit',
                          minute: '2-digit'
                        })
                      : ord.timestamp}
                  </div>
                </div>
              );
            })
          )}
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto mt-2.5 flex flex-col gap-2.5 pr-0.5">
          {/* Real Candle Volume Pressure */}
          <div className="bg-[#0f1524] border border-[#1b2438] rounded-lg p-2.5 space-y-1.5 shrink-0">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold text-gray-300">
                5m Intraday Volume Pressure
              </span>
              {loadingPressure && <RefreshCw className="w-3 h-3 animate-spin text-emerald-400" />}
            </div>

            <div className="w-full h-2 bg-[#1b2336] rounded-full overflow-hidden flex">
              <div
                className="bg-emerald-500 h-full transition-all"
                style={{ width: `${buyPct}%` }}
              ></div>
              <div
                className="bg-red-500 h-full transition-all"
                style={{ width: `${sellPct}%` }}
              ></div>
            </div>

            <div className="flex items-center justify-between text-[10px] font-mono">
              <span className="text-emerald-400 flex items-center gap-1">
                <TrendingUp className="w-3 h-3" />
                Buy Vol {buyPct}%
              </span>
              <span className="text-red-400 flex items-center gap-1">
                Sell Vol {sellPct}%
                <TrendingDown className="w-3 h-3" />
              </span>
            </div>
          </div>

          {/* Broker-Aware 5-Level Order Book */}
          {loadingDepth && !depthData ? (
            <div className="flex-1 flex flex-col items-center justify-center gap-2 text-gray-400 text-xs font-mono">
              <RefreshCw className="w-4 h-4 animate-spin text-emerald-400" />
              <span>Fetching {activeBrokerLabel} depth...</span>
            </div>
          ) : depthError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{depthError}</span>
            </div>
          ) : hasLevels ? (
            <div className="bg-[#0f1524] border border-[#1b2438] rounded-lg p-2.5 flex flex-col gap-2 text-[10px] font-mono">
              <div className="flex items-center justify-between gap-1">
                <div className="flex items-center gap-1.5">
                  <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30 font-semibold">
                    {activeBrokerLabel}
                  </span>
                  <span
                    className={`px-1.5 py-0.5 rounded font-semibold ${
                      depthData?.is_market_open
                        ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                        : 'bg-gray-500/15 text-gray-400 border border-gray-500/30'
                    }`}
                  >
                    {depthData?.is_market_open ? 'LIVE' : 'EOD'}
                  </span>
                </div>
                <span className="text-[9px] text-gray-500 truncate">
                  {depthData?.feed_time || formatINR(depthData?.ltp || ltp)}
                </span>
              </div>

              {depthData?.stale_reason && (
                <div className="text-[9px] text-amber-400 bg-amber-500/10 border border-amber-500/20 rounded px-2 py-1">
                  Cached snapshot: {depthData.stale_reason}
                </div>
              )}

              {/* 5-Level Bid / Ask Ladder */}
              <div className="grid grid-cols-2 gap-1.5">
                {/* Bids */}
                <div className="space-y-1">
                  <div className="flex justify-between text-[9px] text-gray-500 px-1">
                    <span>BID</span>
                    <span>QTY (ORD)</span>
                  </div>
                  {Array.from({ length: 5 }).map((_, idx) => {
                    const row = bids[idx];
                    const w = row ? Math.min(100, Math.round((row.quantity / maxLevelQty) * 100)) : 0;
                    return (
                      <div
                        key={`bid-${idx}`}
                        className="relative overflow-hidden rounded px-1.5 py-0.5 flex items-center justify-between bg-[#090d16]"
                      >
                        <div
                          className="absolute inset-y-0 right-0 bg-emerald-500/15 pointer-events-none"
                          style={{ width: `${w}%` }}
                        />
                        <span className="relative text-emerald-400 font-semibold">
                          {row ? row.price.toFixed(2) : '—'}
                        </span>
                        <span className="relative text-gray-200">
                          {row ? `${formatQty(row.quantity)}` : '—'}
                          {row && row.orders > 0 && (
                            <span className="text-gray-500 ml-0.5">({row.orders})</span>
                          )}
                        </span>
                      </div>
                    );
                  })}
                </div>

                {/* Asks */}
                <div className="space-y-1">
                  <div className="flex justify-between text-[9px] text-gray-500 px-1">
                    <span>ASK</span>
                    <span>QTY (ORD)</span>
                  </div>
                  {Array.from({ length: 5 }).map((_, idx) => {
                    const row = asks[idx];
                    const w = row ? Math.min(100, Math.round((row.quantity / maxLevelQty) * 100)) : 0;
                    return (
                      <div
                        key={`ask-${idx}`}
                        className="relative overflow-hidden rounded px-1.5 py-0.5 flex items-center justify-between bg-[#090d16]"
                      >
                        <div
                          className="absolute inset-y-0 left-0 bg-rose-500/15 pointer-events-none"
                          style={{ width: `${w}%` }}
                        />
                        <span className="relative text-rose-400 font-semibold">
                          {row ? row.price.toFixed(2) : '—'}
                        </span>
                        <span className="relative text-gray-200">
                          {row ? `${formatQty(row.quantity)}` : '—'}
                          {row && row.orders > 0 && (
                            <span className="text-gray-500 ml-0.5">({row.orders})</span>
                          )}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Total Buy vs Sell Queue Ratio */}
              {totQueue > 0 && (
                <div className="space-y-1 pt-1 border-t border-[#182134]">
                  <div className="w-full h-1.5 bg-[#1b2336] rounded-full overflow-hidden flex">
                    <div className="bg-emerald-500 h-full" style={{ width: `${queueBuyPct}%` }} />
                    <div className="bg-rose-500 h-full" style={{ width: `${100 - queueBuyPct}%` }} />
                  </div>
                  <div className="flex justify-between text-[9px]">
                    <span className="text-emerald-400">Tot Bid: {formatQty(totBuy)} ({queueBuyPct}%)</span>
                    <span className="text-rose-400">Tot Ask: {formatQty(totSell)} ({100 - queueBuyPct}%)</span>
                  </div>
                </div>
              )}

              {/* Quote Footer: ATP, Volume, Circuit Limits */}
              <div className="grid grid-cols-3 gap-1 pt-1 border-t border-[#182134] text-[9px] text-gray-400">
                <div>
                  <span className="text-gray-500 block">ATP</span>
                  <span className="text-gray-200">{depthData?.avg_price ? formatINR(depthData.avg_price) : '—'}</span>
                </div>
                <div className="text-center">
                  <span className="text-gray-500 block">Vol</span>
                  <span className="text-gray-200">{depthData?.trade_volume ? formatQty(depthData.trade_volume) : '—'}</span>
                </div>
                <div className="text-right">
                  <span className="text-gray-500 block">LCL / UCL</span>
                  <span className="text-gray-200">
                    {depthData?.lower_circuit && depthData?.upper_circuit
                      ? `${depthData.lower_circuit.toFixed(0)}/${depthData.upper_circuit.toFixed(0)}`
                      : '—'}
                  </span>
                </div>
              </div>
            </div>
          ) : depthData?.available ? (
            <div className="bg-[#0f1524] border border-[#1b2438] rounded-lg p-3 space-y-2 text-[11px] font-mono my-auto">
              <div className="flex items-center justify-between">
                <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30 text-[10px] font-semibold">
                  {activeBrokerLabel}
                </span>
                <span className="text-[10px] text-gray-500">
                  {depthData?.is_market_open ? 'LIVE' : 'MARKET CLOSED'}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 pt-1 text-[10px]">
                <div>
                  <span className="text-gray-500 block">LTP</span>
                  <span className="text-white font-semibold">{formatINR(depthData.ltp || ltp)}</span>
                </div>
                <div>
                  <span className="text-gray-500 block">Prev Close</span>
                  <span className="text-gray-200">{depthData.close ? formatINR(depthData.close) : '—'}</span>
                </div>
                <div>
                  <span className="text-gray-500 block">ATP</span>
                  <span className="text-gray-200">{depthData.avg_price ? formatINR(depthData.avg_price) : '—'}</span>
                </div>
                <div>
                  <span className="text-gray-500 block">Volume</span>
                  <span className="text-gray-200">{depthData.trade_volume ? formatQty(depthData.trade_volume) : '—'}</span>
                </div>
              </div>
              <p className="text-[10px] text-gray-400 font-sans pt-1 border-t border-[#182134]">
                No active Bid/Ask queue returned right now (outside live matching hours).
              </p>
            </div>
          ) : (
            <div className="bg-[#0f1524] border border-amber-500/25 rounded-lg p-3 text-center space-y-2 my-auto">
              <div className="w-8 h-8 mx-auto rounded-full bg-amber-500/10 border border-amber-500/30 flex items-center justify-center text-amber-400">
                <Lock className="w-4 h-4" />
              </div>
              <div className="flex items-center justify-center gap-1.5">
                <span className="text-xs font-bold text-white">Market Depth Unavailable</span>
                <span className="px-1.5 py-0.5 rounded bg-[#161f32] text-gray-300 border border-[#232f48] text-[9px] font-mono">
                  {activeBrokerLabel}
                </span>
              </div>
              <p className="text-[11px] text-gray-400 leading-relaxed">
                {depthData?.reason ||
                  'Connect a live broker (Angel One currently supported) to view real 5-level Bid/Ask order book.'}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
