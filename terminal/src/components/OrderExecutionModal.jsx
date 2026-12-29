import React, { useState, useEffect } from 'react';
import { X, ShoppingCart, ShieldCheck, AlertTriangle, Calculator, ArrowRight, TrendingUp, TrendingDown, Percent, Info, CheckCircle2, ExternalLink, Loader2 } from 'lucide-react';
import { api, apiUrl } from '../services/api';
import InfoTooltip from './InfoTooltip';

const MAX_QUANTITY = 100000;
const MAX_PRICE = 1000000;

function formatMoneyCompact(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '₹—';
  const abs = Math.abs(Math.round(num));
  if (abs >= 1e10) return '₹999+ Cr';
  if (abs >= 1e7) return `₹${(abs / 1e7).toFixed(2)} Cr`;
  return `₹${abs.toLocaleString('en-IN')}`;
}

function formatPctBadge(pct) {
  if (!Number.isFinite(pct)) return '—';
  if (pct > 999) return '>+999%';
  if (pct < -999) return '<-999%';
  return `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%`;
}

function sanitizeIntInput(raw, max) {
  if (raw === '') return '';
  const digits = String(raw).replace(/\D/g, '');
  if (!digits) return '';
  const n = parseInt(digits, 10);
  if (!Number.isFinite(n)) return '';
  return n > max ? String(max) : String(n);
}

function sanitizePriceInput(raw, max) {
  if (raw === '') return '';
  const cleaned = String(raw);
  const n = Number(cleaned);
  if (!Number.isFinite(n)) return '';
  if (n > max) return String(max);
  return cleaned;
}

export default function OrderExecutionModal({
  isOpen,
  onClose,
  stock,
  onConfirmOrder,
  availableCash,
  dematMode = 'SANDBOX',
  brokerName = 'Broker',
  isMarketOpen = true,
  onViewDemat
}) {
  const isLiveMode = dematMode === 'LIVE_DEMAT';
  const isLiveAfterHours = isLiveMode && isMarketOpen === false;

  const [liveLtp, setLiveLtp] = useState(() => Number(stock?.ltp || 0));
  const [livePlan, setLivePlan] = useState(() => stock?.trade_plan || null);
  const [isFetchingLivePrice, setIsFetchingLivePrice] = useState(false);

  const ltp = liveLtp || Number(stock?.ltp || 0);
  
  // Percentages and target levels from trade plan
  const slDefault = livePlan?.stop_loss_price || Number((ltp * 0.9722).toFixed(2));
  const targetDefault = livePlan?.target_1_price || Number((ltp * 1.0555).toFixed(2));

  const [product, setProduct] = useState('CNC'); // 'CNC' (Demat Delivery) or 'MIS' (Intraday)
  const [orderType, setOrderType] = useState(isLiveAfterHours ? 'LIMIT' : 'MARKET');
  const [limitPrice, setLimitPrice] = useState(() => Number(Number(stock?.ltp || 0).toFixed(2)));
  const [quantity, setQuantity] = useState(10); // Sensible, clear default quantity (10 shares)
  const [slPrice, setSlPrice] = useState(slDefault);
  const [targetPrice, setTargetPrice] = useState(targetDefault);
  const [gttEnabled, setGttEnabled] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [receipt, setReceipt] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [isResettingKs, setIsResettingKs] = useState(false);
  const [upcomingEvents, setUpcomingEvents] = useState([]);

  // Sync defaults & fetch fresh live LTP when modal opens for a stock
  useEffect(() => {
    if (!isOpen || !stock) return;
    const controller = new AbortController();
    let cancelled = false;
    const initialLtp = Number(stock.ltp || 0);
    setLiveLtp(initialLtp);
    setLivePlan(stock.trade_plan || null);
    const defaultQty = initialLtp > 5000 ? 2 : (initialLtp > 2000 ? 5 : (initialLtp > 500 ? 15 : 50));
    setProduct('CNC');
    setOrderType(isLiveAfterHours ? 'LIMIT' : 'MARKET');
    setLimitPrice(Number(initialLtp.toFixed(2)));
    setQuantity(defaultQty);
    setSlPrice(stock.trade_plan?.stop_loss_price || Number((initialLtp * 0.9722).toFixed(2)));
    setTargetPrice(stock.trade_plan?.target_1_price || Number((initialLtp * 1.0555).toFixed(2)));
    setReceipt(null);
    setSubmitError(null);
    setUpcomingEvents([]);

    setIsFetchingLivePrice(true);
    fetch(apiUrl(`/api/v1/scan/stock/${stock.symbol}`), { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((json) => {
        if (!cancelled && json?.data?.ltp > 0) {
          const freshLtp = Number(json.data.ltp);
          const freshPlan = json.data.trade_plan || stock.trade_plan || null;
          setLiveLtp(freshLtp);
          setLivePlan(freshPlan);
          setLimitPrice(Number(freshLtp.toFixed(2)));
          setSlPrice(freshPlan?.stop_loss_price || Number((freshLtp * 0.9722).toFixed(2)));
          setTargetPrice(freshPlan?.target_1_price || Number((freshLtp * 1.0555).toFixed(2)));
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setIsFetchingLivePrice(false);
      });

    api.scan.getCorporateEvents(stock.symbol)
      .then((res) => {
        if (!cancelled && Array.isArray(res?.events)) {
          setUpcomingEvents(res.events.filter((e) => e.days_away <= 10));
        }
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [isOpen, stock]);

  if (!isOpen || !stock) return null;

  // Derived financial calculations with safety for typing / empty inputs
  const effectiveQty = quantity === '' ? 0 : (Number(quantity) || 0);
  const effectiveExecPrice = orderType === 'LIMIT' ? (Number(limitPrice) || ltp) : ltp;
  const effectiveSl = slPrice === '' ? slDefault : (Number(slPrice) || slDefault);
  const effectiveTarget = targetPrice === '' ? targetDefault : (Number(targetPrice) || targetDefault);

  const totalInvestment = Math.round(effectiveExecPrice * effectiveQty);
  const entryPrice = effectiveExecPrice > 0 ? effectiveExecPrice : ltp;
  const slDiff = entryPrice - effectiveSl;
  const slPct = entryPrice > 0 ? ((effectiveSl - entryPrice) / entryPrice) * 100 : 0;
  const maxLossINR = Math.round(slDiff * effectiveQty);
  const isSlInvalid = gttEnabled && entryPrice > 0 && effectiveSl >= entryPrice;

  const targetDiff = effectiveTarget - entryPrice;
  const targetPct = entryPrice > 0 ? ((effectiveTarget - entryPrice) / entryPrice) * 100 : 0;
  const maxProfitINR = Math.round(targetDiff * effectiveQty);
  const isTargetInvalid = gttEnabled && entryPrice > 0 && effectiveTarget <= entryPrice;
  const hasInvalidGtt = isSlInvalid || isTargetInvalid;

  const hasSufficientFunds = (availableCash !== undefined && availableCash !== null ? availableCash : 10000) >= totalInvestment;

  const submitOrder = async (scripConsent = false) => {
    const finalQty = Math.min(MAX_QUANTITY, Math.max(1, parseInt(quantity, 10) || 1));
    const finalSl = Math.min(MAX_PRICE, Number(slPrice) || slDefault);
    const finalTarget = Math.min(MAX_PRICE, Number(targetPrice) || targetDefault);

    if (orderType === 'LIMIT' && (effectiveExecPrice <= 0 || effectiveExecPrice > MAX_PRICE)) {
      setSubmitError(`Limit price must be between ₹0.05 and ₹${MAX_PRICE.toLocaleString('en-IN')}.`);
      return;
    }

    if (gttEnabled && entryPrice > 0) {
      if (finalSl >= entryPrice) {
        setSubmitError(`Stop-Loss (₹${finalSl.toFixed(2)}) must be below entry price (₹${entryPrice.toFixed(2)}).`);
        return;
      }
      if (finalTarget <= entryPrice) {
        setSubmitError(`Target 1 (₹${finalTarget.toFixed(2)}) must be above entry price (₹${entryPrice.toFixed(2)}).`);
        return;
      }
    }

    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const orderPayload = {
        symbol: stock.symbol,
        quantity: finalQty,
        side: 'BUY',
        product,
        order_type: orderType,
        price: orderType === 'LIMIT' ? effectiveExecPrice : null,
        sl_price: gttEnabled ? finalSl : null,
        target_price: gttEnabled ? finalTarget : null,
        scrip_consent: Boolean(scripConsent)
      };
      const result = await onConfirmOrder(orderPayload);
      if (result && result.success !== false) {
        const execPrice = Number(result?.order?.price ?? ltp);
        setReceipt({
          symbol: stock.symbol,
          quantity: finalQty,
          price: execPrice,
          totalInvestment: Math.round(execPrice * finalQty),
          slPrice: gttEnabled ? finalSl : null,
          targetPrice: gttEnabled ? finalTarget : null,
          product,
          broker: result.broker || 'SANDBOX DEMAT',
          orderId: result.order_id || `ORD-${Date.now().toString().slice(-6)}`,
          timestamp: new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
        });
      } else {
        setSubmitError(result?.detail || 'Failed to place order.');
      }
    } catch (err) {
      setSubmitError(err?.message || 'Error executing order.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    submitOrder(false);
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-2.5 sm:p-4 overscroll-contain"
      onClick={() => { if (!isSubmitting) onClose(); }}
    >
      <div
        className="bg-[#0c101a] border border-[#20293d] rounded-2xl w-full max-w-lg max-h-[94dvh] sm:max-h-[92vh] flex flex-col overflow-hidden shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header (pinned) */}
        <div className="shrink-0 flex items-center justify-between gap-2 px-4 py-3 sm:px-5 sm:py-3.5 border-b border-[#1b2336]">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className={`p-2 rounded-lg border shrink-0 ${
              receipt
                ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30'
                : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
            }`}>
              {receipt ? <CheckCircle2 className="w-5 h-5 text-emerald-400" /> : <ShoppingCart className="w-4 h-4" />}
            </span>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h3 className="text-sm sm:text-base font-bold text-white tracking-tight truncate">
                  {receipt ? 'Order Executed & Filled! 🚀' : 'Execute Demat Order'}
                </h3>
                <span className="text-[10px] font-mono bg-[#161f30] text-gray-300 border border-[#24314c] px-2 py-0.5 rounded shrink-0">
                  {stock.symbol}
                </span>
              </div>
              <p className="text-[11px] sm:text-xs text-gray-400 font-mono mt-0.5 truncate">
                {receipt
                  ? `Executed in Demat Portfolio • Ref: ${receipt.orderId}`
                  : <>Current Market Price: <strong className="text-white font-bold">₹{ltp?.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong></>
                }
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="shrink-0 p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* RECEIPT VIEW */}
        {receipt ? (
          <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 py-3.5 sm:px-5 sm:py-4 space-y-4 text-xs">
            {/* Status card */}
            <div className="p-3.5 bg-emerald-950/20 border border-emerald-500/30 rounded-xl space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-emerald-400 font-bold flex items-center gap-1.5 text-xs">
                  <CheckCircle2 className="w-4 h-4" />
                  STATUS: 100% FILLED (SANDBOX DEMAT)
                </span>
                <span className="font-mono text-[11px] text-gray-400">{receipt.timestamp}</span>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-emerald-900/30 font-mono text-[11px]">
                <div>
                  <span className="text-gray-400 block text-[10px] uppercase">Filled Quantity</span>
                  <strong className="text-white font-bold text-sm">{receipt.quantity} Shares</strong>
                </div>
                <div>
                  <span className="text-gray-400 block text-[10px] uppercase">Execution Price</span>
                  <strong className="text-emerald-300 font-bold text-sm">₹{receipt.price.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
                </div>
                <div>
                  <span className="text-gray-400 block text-[10px] uppercase">Total Capital Allocated</span>
                  <strong className="text-white font-bold">₹{receipt.totalInvestment.toLocaleString('en-IN')}</strong>
                </div>
                <div>
                  <span className="text-gray-400 block text-[10px] uppercase">Product Mode</span>
                  <strong className="text-blue-400 font-bold">{receipt.product} (Demat Delivery)</strong>
                </div>
              </div>
            </div>

            {/* AutoTrader & GTT Target Details */}
            {receipt.targetPrice && (
              <div className="p-3 bg-[#131b2c] border border-[#202b40] rounded-xl space-y-2">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-gray-300 font-semibold flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-cyan-400" />
                    Auto-Trader Daemon Active
                  </span>
                  <span className="text-emerald-400 font-mono text-[10px] bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded">
                    Active Monitoring
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs font-mono">
                  <div className="p-2 bg-[#0c101a] rounded border border-emerald-500/20">
                    <span className="text-gray-400 text-[10px] block">Target 1 ({receipt.price > 0 ? `+${(((receipt.targetPrice - receipt.price) / receipt.price) * 100).toFixed(1)}%` : 'Target'})</span>
                    <strong className="text-emerald-400">₹{receipt.targetPrice.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
                  </div>
                  <div className="p-2 bg-[#0c101a] rounded border border-rose-500/20">
                    <span className="text-gray-400 text-[10px] block">Stop-Loss ({receipt.price > 0 ? `${(((receipt.slPrice - receipt.price) / receipt.price) * 100).toFixed(1)}%` : 'SL'})</span>
                    <strong className="text-rose-400">₹{receipt.slPrice.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
                  </div>
                </div>
                <p className="text-[10px] text-gray-400 leading-relaxed">
                  💡 The background Auto-Trader cycle will autonomously square off this position once Target 1 or Stop-Loss is touched.
                </p>
              </div>
            )}

            {/* Action Buttons */}
            <div className="flex items-center gap-2.5 pt-2">
              {onViewDemat && (
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onViewDemat();
                  }}
                  className="flex-1 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-bold text-xs flex items-center justify-center gap-2 transition-colors shadow-lg cursor-pointer"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  View in Demat Portfolio
                </button>
              )}
              <button
                type="button"
                onClick={onClose}
                className="px-5 py-2.5 rounded-xl bg-[#1b2336] hover:bg-[#253147] text-gray-200 font-bold text-xs transition-colors cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="flex flex-col flex-1 min-h-0 text-xs">
            {/* Scrollable Body */}
            <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 py-3 sm:px-5 space-y-2.5">
              {submitError && (
                <div className="p-2.5 bg-rose-500/10 border border-rose-500/30 rounded-lg text-rose-300 text-xs font-mono space-y-2">
                  <div>⚠️ {submitError}</div>
                  {/kill switch/i.test(submitError) && (
                    <button
                      type="button"
                      disabled={isResettingKs}
                      onClick={async () => {
                        setIsResettingKs(true);
                        try {
                          await api.trade.resetKillSwitch();
                          setSubmitError(null);
                        } catch (err) {
                          setSubmitError(err?.message || 'Failed to reset kill switch.');
                        } finally {
                          setIsResettingKs(false);
                        }
                      }}
                      className="px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/40 text-rose-100 text-[11px] font-sans font-semibold transition-colors disabled:opacity-50 cursor-pointer"
                    >
                      {isResettingKs ? 'Resetting...' : 'Reset Kill Switch'}
                    </button>
                  )}
                  {/AB4036|cautionary/i.test(submitError) && (
                    <button
                      type="button"
                      disabled={isSubmitting}
                      onClick={() => submitOrder(true)}
                      className="px-2.5 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/40 text-amber-100 text-[11px] font-sans font-semibold transition-colors disabled:opacity-50 cursor-pointer"
                    >
                      {isSubmitting ? 'Submitting...' : 'I Acknowledge Warning — Retry with Consent'}
                    </button>
                  )}
                </div>
              )}

              {/* 1. Product Type Selector */}
              <div>
                <label className="text-gray-400 font-semibold block mb-1">Product Type</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setProduct('CNC')}
                    className={`py-1.5 px-3 rounded-lg font-semibold border transition-all text-left flex items-center justify-between cursor-pointer ${
                      product === 'CNC'
                        ? 'bg-blue-500/15 border-blue-500 text-blue-300'
                        : 'bg-[#121724] border-[#1e2638] text-gray-400 hover:text-gray-200'
                    }`}
                  >
                    <div>
                      <span className="block font-bold leading-tight">CNC</span>
                      <span className="text-[10px] opacity-75">Delivery (Hold in Demat)</span>
                    </div>
                    {product === 'CNC' && <div className="w-2 h-2 rounded-full bg-blue-500 shrink-0"></div>}
                  </button>
                  <button
                    type="button"
                    onClick={() => setProduct('MIS')}
                    className={`py-1.5 px-3 rounded-lg font-semibold border transition-all text-left flex items-center justify-between cursor-pointer ${
                      product === 'MIS'
                        ? 'bg-blue-500/15 border-blue-500 text-blue-300'
                        : 'bg-[#121724] border-[#1e2638] text-gray-400 hover:text-gray-200'
                    }`}
                  >
                    <div>
                      <span className="block font-bold leading-tight">MIS</span>
                      <span className="text-[10px] opacity-75">Intraday (Square off 15:15)</span>
                    </div>
                    {product === 'MIS' && <div className="w-2 h-2 rounded-full bg-blue-500 shrink-0"></div>}
                  </button>
                </div>
              </div>

              {/* 1b. Order Type (MARKET / LIMIT) & Limit Price */}
              <div>
                <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                  <label className="text-gray-400 font-semibold">Order Type</label>
                  {isLiveAfterHours && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                      After-Hours AMO • LIMIT Required
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    disabled={isLiveAfterHours}
                    onClick={() => setOrderType('MARKET')}
                    className={`py-1.5 px-3 rounded-lg font-semibold border transition-all text-left flex items-center justify-between ${
                      isLiveAfterHours
                        ? 'bg-[#0e131e] border-[#192030] text-gray-600 cursor-not-allowed opacity-60'
                        : orderType === 'MARKET'
                        ? 'bg-blue-500/15 border-blue-500 text-blue-300 cursor-pointer'
                        : 'bg-[#121724] border-[#1e2638] text-gray-400 hover:text-gray-200 cursor-pointer'
                    }`}
                  >
                    <div>
                      <span className="block font-bold leading-tight">MARKET</span>
                      <span className="text-[10px] opacity-75">Execute at live LTP</span>
                    </div>
                    {orderType === 'MARKET' && <div className="w-2 h-2 rounded-full bg-blue-500 shrink-0"></div>}
                  </button>
                  <button
                    type="button"
                    onClick={() => setOrderType('LIMIT')}
                    className={`py-1.5 px-3 rounded-lg font-semibold border transition-all text-left flex items-center justify-between cursor-pointer ${
                      orderType === 'LIMIT'
                        ? 'bg-blue-500/15 border-blue-500 text-blue-300'
                        : 'bg-[#121724] border-[#1e2638] text-gray-400 hover:text-gray-200'
                    }`}
                  >
                    <div>
                      <span className="block font-bold leading-tight">LIMIT</span>
                      <span className="text-[10px] opacity-75">Cap max buy price</span>
                    </div>
                    {orderType === 'LIMIT' && <div className="w-2 h-2 rounded-full bg-blue-500 shrink-0"></div>}
                  </button>
                </div>
                {orderType === 'LIMIT' && (
                  <div className="mt-2">
                    <label className="text-gray-400 font-semibold block mb-1">Limit Price (₹)</label>
                    <input
                      type="number"
                      step="0.01"
                      min="0.01"
                      max={MAX_PRICE}
                      value={limitPrice}
                      onChange={(e) => setLimitPrice(sanitizePriceInput(e.target.value, MAX_PRICE))}
                      onBlur={() => {
                        if (!limitPrice || Number(limitPrice) <= 0) {
                          setLimitPrice(Number(ltp.toFixed(2)));
                        }
                      }}
                      className="w-full bg-[#121724] border border-[#1e2638] rounded-lg px-3 py-1.5 text-white font-mono font-bold focus:outline-none focus:border-blue-500 text-sm"
                    />
                  </div>
                )}
              </div>

              {/* 2. Quantity & Capital Calculator */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="min-w-0">
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <label className="text-gray-400 font-semibold">Quantity (Shares)</label>
                    <span className="text-[10px] font-mono text-gray-500">Max {MAX_QUANTITY.toLocaleString('en-IN')}</span>
                  </div>
                  <input
                    type="number"
                    min="1"
                    max={MAX_QUANTITY}
                    step="1"
                    value={quantity}
                    onChange={(e) => setQuantity(sanitizeIntInput(e.target.value, MAX_QUANTITY))}
                    onBlur={() => {
                      if (!quantity || Number(quantity) <= 0) {
                        setQuantity(10);
                      }
                    }}
                    className="w-full bg-[#121724] border border-[#1e2638] rounded-lg px-3 py-1.5 text-white font-mono font-bold focus:outline-none focus:border-emerald-500 text-sm"
                  />
                </div>
                <div className="min-w-0">
                  <label className="text-gray-400 font-semibold block mb-1">Required Margin / Cash</label>
                  <div className="w-full bg-[#121724] border border-[#1e2638] rounded-lg px-3 py-1.5 text-white font-mono font-bold text-sm flex items-center justify-between gap-2 overflow-hidden">
                    <span className="truncate min-w-0" title={`₹${totalInvestment.toLocaleString('en-IN')}`}>
                      {formatMoneyCompact(totalInvestment)}
                    </span>
                    <span className={`text-[10px] px-1.5 py-0.5 rounded shrink-0 ${
                      hasSufficientFunds ? 'bg-emerald-500/20 text-emerald-400' : 'bg-rose-500/20 text-rose-400'
                    }`}>
                      {hasSufficientFunds ? 'Sufficient' : 'Insufficient'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Quick Quantity Presets */}
              <div className="flex items-center flex-wrap gap-1.5">
                <span className="text-[10px] text-gray-500 font-semibold uppercase">Presets:</span>
                {[5, 10, 25, 50, 100].map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setQuantity(preset)}
                    className={`text-[11px] font-mono px-2 py-0.5 rounded border transition-colors cursor-pointer ${
                      quantity === preset
                        ? 'bg-blue-500/15 text-blue-300 border-blue-500/40 font-bold'
                        : 'bg-[#10141f] text-gray-400 border-[#1a2334] hover:text-white hover:bg-[#161d2d]'
                    }`}
                  >
                    {preset}
                  </button>
                ))}
              </div>

              {/* 3. Institutional Trade Plan & GTT Stop-Loss / Target */}
              <div className="border border-[#1b2336] rounded-xl p-2.5 bg-[#0d121c] space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <ShieldCheck className="w-4 h-4 text-blue-400 shrink-0" />
                    <span className="font-bold text-gray-200 truncate">Institutional Risk Protection (GTT OCO)</span>
                    <InfoTooltip text="One-Cancels-Other bracket: automatically books profit at Target 1 or exits at Stop-Loss if triggered." />
                  </div>
                  <button
                    type="button"
                    onClick={() => setGttEnabled(!gttEnabled)}
                    className={`text-[10px] font-mono px-2 py-0.5 rounded border transition-all cursor-pointer shrink-0 ${
                      gttEnabled
                        ? 'bg-blue-500/15 border-blue-500/40 text-blue-300 font-bold'
                        : 'bg-gray-800 border-gray-700 text-gray-400'
                    }`}
                  >
                    {gttEnabled ? 'ENABLED' : 'DISABLED'}
                  </button>
                </div>

                {gttEnabled && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {/* Stop-Loss Input Card */}
                    <div className={`min-w-0 overflow-hidden bg-[#090d15] p-2 rounded-lg border space-y-1.5 ${
                      isSlInvalid ? 'border-amber-500/50' : 'border-rose-500/20'
                    }`}>
                      <div className="flex items-center justify-between gap-2 min-w-0">
                        <span className="text-gray-400 text-[11px] flex items-center gap-1 whitespace-nowrap shrink-0">
                          <TrendingDown className="w-3 h-3 text-rose-400 shrink-0" /> Stop-Loss
                        </span>
                        <span className={`font-mono font-bold text-[10px] border px-1.5 py-0.5 rounded whitespace-nowrap shrink-0 ${
                          isSlInvalid
                            ? 'text-amber-400 bg-amber-500/10 border-amber-500/30'
                            : 'text-rose-400 bg-rose-500/10 border-rose-500/20'
                        }`}>
                          {formatPctBadge(slPct)}
                        </span>
                      </div>
                      <div className="relative">
                        <input
                          type="number"
                          step="0.01"
                          min="0.01"
                          max={MAX_PRICE}
                          value={slPrice}
                          onChange={(e) => setSlPrice(sanitizePriceInput(e.target.value, MAX_PRICE))}
                          onBlur={() => {
                            if (!slPrice || Number(slPrice) <= 0) {
                              setSlPrice(slDefault);
                            }
                          }}
                          className={`w-full bg-[#111723] border rounded px-2.5 py-1 font-mono font-bold text-xs focus:outline-none ${
                            isSlInvalid
                              ? 'border-amber-500/60 text-amber-400'
                              : 'border-[#253147] text-rose-400'
                          }`}
                        />
                      </div>
                      {isSlInvalid ? (
                        <div className="text-[10px] text-amber-400 font-medium pt-1 border-t border-[#1e2638] truncate">
                          Must be below ₹{entryPrice.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                        </div>
                      ) : (
                        <div className="flex items-center justify-between gap-2 text-[11px] text-gray-400 pt-1 border-t border-[#1e2638] min-w-0">
                          <span className="whitespace-nowrap shrink-0">Risk:</span>
                          <strong className="text-rose-400 font-mono truncate min-w-0" title={`-₹${Math.abs(maxLossINR).toLocaleString('en-IN')}`}>
                            -{formatMoneyCompact(maxLossINR)}
                          </strong>
                        </div>
                      )}
                    </div>

                    {/* Target 1 Input Card */}
                    <div className={`min-w-0 overflow-hidden bg-[#090d15] p-2 rounded-lg border space-y-1.5 ${
                      isTargetInvalid ? 'border-amber-500/50' : 'border-emerald-500/20'
                    }`}>
                      <div className="flex items-center justify-between gap-2 min-w-0">
                        <span className="text-gray-400 text-[11px] flex items-center gap-1 whitespace-nowrap shrink-0">
                          <TrendingUp className="w-3 h-3 text-emerald-400 shrink-0" /> Target 1
                        </span>
                        <span className={`font-mono font-bold text-[10px] border px-1.5 py-0.5 rounded whitespace-nowrap shrink-0 ${
                          isTargetInvalid
                            ? 'text-amber-400 bg-amber-500/10 border-amber-500/30'
                            : 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20'
                        }`}>
                          {formatPctBadge(targetPct)}
                        </span>
                      </div>
                      <div className="relative">
                        <input
                          type="number"
                          step="0.01"
                          min="0.01"
                          max={MAX_PRICE}
                          value={targetPrice}
                          onChange={(e) => setTargetPrice(sanitizePriceInput(e.target.value, MAX_PRICE))}
                          onBlur={() => {
                            if (!targetPrice || Number(targetPrice) <= 0) {
                              setTargetPrice(targetDefault);
                            }
                          }}
                          className={`w-full bg-[#111723] border rounded px-2.5 py-1 font-mono font-bold text-xs focus:outline-none ${
                            isTargetInvalid
                              ? 'border-amber-500/60 text-amber-400'
                              : 'border-[#253147] text-emerald-400'
                          }`}
                        />
                      </div>
                      {isTargetInvalid ? (
                        <div className="text-[10px] text-amber-400 font-medium pt-1 border-t border-[#1e2638] truncate">
                          Must be above ₹{entryPrice.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                        </div>
                      ) : (
                        <div className="flex items-center justify-between gap-2 text-[11px] text-gray-400 pt-1 border-t border-[#1e2638] min-w-0">
                          <span className="whitespace-nowrap shrink-0">Reward:</span>
                          <strong className="text-emerald-400 font-mono truncate min-w-0" title={`+₹${Math.abs(maxProfitINR).toLocaleString('en-IN')}`}>
                            +{formatMoneyCompact(maxProfitINR)}
                          </strong>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Non-blocking Earnings / Corporate Action Risk Guard */}
              {upcomingEvents.length > 0 && (
                <div className="bg-amber-500/10 border border-amber-500/35 rounded-xl p-2 flex items-start gap-2 text-xs">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                  <div>
                    <strong className="text-amber-300">Event Risk Guard:</strong>{' '}
                    <span className="text-gray-200 font-mono text-[11px]">
                      {upcomingEvents[0].title} on {upcomingEvents[0].date} ({upcomingEvents[0].days_away === 0 ? 'Today' : `in ${upcomingEvents[0].days_away}d`})
                    </span>
                    <span className="block text-[10px] text-amber-300/80 mt-0.5">
                      Higher overnight gap / volatility risk around event dates.
                    </span>
                  </div>
                </div>
              )}

              {isLiveMode && (
                <div className="px-2.5 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[10.5px] font-mono flex items-start sm:items-center gap-2 leading-snug">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-rose-400 mt-0.5 sm:mt-0" />
                  <span>LIVE DEMAT ORDER: Submitting will place a real order on your connected {brokerName} account.</span>
                </div>
              )}
            </div>

            {/* 4. Pinned Footer: Order Execution Summary & Confirmation */}
            <div className="shrink-0 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2.5 px-4 py-3 sm:px-5 border-t border-[#1b2336] bg-[#0a0e17] text-xs">
              <div className="min-w-0 flex-1 overflow-hidden">
                <div className="flex items-baseline gap-1.5 min-w-0">
                  <span className="text-gray-400 shrink-0">Total:</span>
                  <span
                    className="font-mono font-bold text-white text-base truncate min-w-0"
                    title={`₹${totalInvestment.toLocaleString('en-IN')}`}
                  >
                    {formatMoneyCompact(totalInvestment)}
                  </span>
                  <span className="text-[10px] text-gray-500 font-mono shrink-0 whitespace-nowrap">
                    ({effectiveQty.toLocaleString('en-IN')} sh)
                  </span>
                </div>
                <span className="text-[10px] text-emerald-400/80 font-mono block mt-0.5 truncate">
                  ⚡ Instant trade alert receipt dispatched on fill
                </span>
              </div>

              <button
                type="submit"
                disabled={!hasSufficientFunds || hasInvalidGtt || isSubmitting}
                className={`w-full sm:w-auto shrink-0 whitespace-nowrap px-5 py-2.5 rounded-xl text-white font-bold text-xs transition-colors shadow-lg disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer ${
                  isLiveMode ? 'bg-rose-600 hover:bg-rose-500' : 'bg-emerald-600 hover:bg-emerald-500'
                }`}
              >
                {isSubmitting ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Executing...</span>
                  </>
                ) : (
                  isLiveMode ? `Confirm Live Buy (${brokerName})` : 'Confirm Paper Buy'
                )}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
