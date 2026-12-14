import React, { useState, useEffect } from 'react';
import HeaderNavbar from './components/HeaderNavbar';
import IndexScannerBar from './components/IndexScannerBar';
import MondayTop15Panel from './components/MondayTop15Panel';
import ScannerTable from './components/ScannerTable';
import StockConfluenceCard from './components/StockConfluenceCard';
import DematPortfolioModal from './components/DematPortfolioModal';
import OrderExecutionModal from './components/OrderExecutionModal';
import WhatsAppPreviewModal from './components/WhatsAppPreviewModal';
import AlertConfigModal from './components/AlertConfigModal';
import ConnectBrokerModal from './components/ConnectBrokerModal';
import NiftyIndexChartModal from './components/NiftyIndexChartModal';
import PortfolioPositionsPanel from './components/PortfolioPositionsPanel';
import RecentIposPanel from './components/RecentIposPanel';
import AuthModal from './components/AuthModal';
import {
  getCurrentUser,
  onAuthStateChange,
  signOut,
  touchActivity,
  isSessionExpiredByInactivity
} from './services/supabaseAuth';
import { api } from './services/api';
import { formatINR, formatBuyZone, formatHorizon } from './utils/formatters';
import { Layers, ArrowUpRight, TrendingUp, Calendar, Zap, RefreshCw, BarChart2, Columns, Rows, Eye, Briefcase, ShoppingCart, CheckCircle2, Sparkles, ChevronDown, ChevronUp, Rocket } from 'lucide-react';

export default function App() {
  const [market, setMarket] = useState(null);
  const [demat, setDemat] = useState(null);

  const [mondayData, setMondayData] = useState(null);
  const [selectedStock, setSelectedStock] = useState(null);
  const [selectedIndex, setSelectedIndex] = useState('NIFTY_AUTO');
  const [indexScanResult, setIndexScanResult] = useState(null);
  const [isScanningIndex, setIsScanningIndex] = useState(false);
  const [isRefreshingMonday, setIsRefreshingMonday] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchError, setSearchError] = useState(null);
  const [activeMainTab, setActiveMainTab] = useState('MONDAY_WATCHLIST');
  const [ipoData, setIpoData] = useState(null);
  const [ipoDays, setIpoDays] = useState(365);
  const [isLoadingIpos, setIsLoadingIpos] = useState(false);
  const [layoutMode, setLayoutMode] = useState('SPLIT_SCREEN'); // 'SPLIT_SCREEN' or 'STACKED'
  const [autotrader, setAutotrader] = useState(null);

  // Modals
  const [isDematModalOpen, setIsDematModalOpen] = useState(false);
  const [isConnectBrokerOpen, setIsConnectBrokerOpen] = useState(false);
  const [isNiftyChartOpen, setIsNiftyChartOpen] = useState(false);
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false);
  const [orderModalStock, setOrderModalStock] = useState(null);
  const [isWhatsAppModalOpen, setIsWhatsAppModalOpen] = useState(false);
  const [whatsAppModalStock, setWhatsAppModalStock] = useState(null);
  const [isWhatsAppConfigOpen, setIsWhatsAppConfigOpen] = useState(false);
  const [whatsAppPhone, setWhatsAppPhone] = useState(localStorage.getItem('pulse91_whatsapp_phone') || '');
  const [isDeepDiveModalOpen, setIsDeepDiveModalOpen] = useState(false);
  const [orderToast, setOrderToast] = useState(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [currentUser, setCurrentUser] = useState(null);
  const [marketBrief, setMarketBrief] = useState(null);
  const [isBriefOpen, setIsBriefOpen] = useState(false);
  const [isBriefLoading, setIsBriefLoading] = useState(false);

  const fetchMarketBrief = async (refresh = false) => {
    setIsBriefLoading(true);
    try {
      const data = await api.scan.getMarketBrief(refresh);
      if (data?.success) setMarketBrief(data);
    } catch {
      // Non-fatal
    } finally {
      setIsBriefLoading(false);
    }
  };

  // Sync Auth session on mount & handle OAuth popup callback if inside popup
  useEffect(() => {
    const isOAuthPopup = window.opener && window.location.search.includes('oauth_popup=1');
    if (isOAuthPopup) {
      getCurrentUser()
        .then(() => {
          setTimeout(() => {
            window.opener.postMessage({ type: 'PULSE91_OAUTH_COMPLETE' }, window.location.origin);
            window.close();
          }, 300);
        })
        .catch(() => {
          window.opener.postMessage({ type: 'PULSE91_OAUTH_COMPLETE' }, window.location.origin);
          window.close();
        });
      return;
    }

    getCurrentUser()
      .then(async (user) => {
        if (user && isSessionExpiredByInactivity()) {
          await signOut().catch(() => {});
          setCurrentUser(null);
          setOrderToast({
            type: 'EXIT',
            message: 'Session expired after 1 hour of inactivity. Please sign in again.'
          });
          setTimeout(() => setOrderToast(null), 6000);
        } else {
          if (user) touchActivity();
          setCurrentUser(user);
        }
      })
      .catch(() => {});
    const authSub = onAuthStateChange((_event, session) => {
      if (session?.user) touchActivity();
      setCurrentUser(session?.user || null);
      fetchDemat();
    });
    return () => authSub?.data?.subscription?.unsubscribe();
  }, []);

  // Lock background page scroll whenever any modal is open
  useEffect(() => {
    const anyModalOpen = Boolean(
      isDematModalOpen ||
      isConnectBrokerOpen ||
      isNiftyChartOpen ||
      isOrderModalOpen ||
      isWhatsAppModalOpen ||
      isWhatsAppConfigOpen ||
      (isDeepDiveModalOpen && selectedStock) ||
      isAuthModalOpen
    );
    document.body.style.overflow = anyModalOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [
    isDematModalOpen,
    isConnectBrokerOpen,
    isNiftyChartOpen,
    isOrderModalOpen,
    isWhatsAppModalOpen,
    isWhatsAppConfigOpen,
    isDeepDiveModalOpen,
    selectedStock,
    isAuthModalOpen
  ]);

  // 1-Hour Inactivity Auto-Logout Watcher for Authenticated Users
  useEffect(() => {
    if (!currentUser) return;

    let lastWrite = 0;
    const handleActivity = () => {
      const now = Date.now();
      if (now - lastWrite > 15000) {
        lastWrite = now;
        touchActivity();
      }
    };

    const events = ['mousedown', 'keydown', 'scroll', 'touchstart'];
    events.forEach((evt) => window.addEventListener(evt, handleActivity, { passive: true }));

    const interval = setInterval(async () => {
      if (isSessionExpiredByInactivity()) {
        await signOut().catch(() => {});
        setCurrentUser(null);
        fetchDemat();
        fetchAutotraderStatus();
        setOrderToast({
          type: 'EXIT',
          message: 'Session expired after 1 hour of inactivity. Please sign in again.'
        });
        setTimeout(() => setOrderToast(null), 6000);
      }
    }, 30000);

    return () => {
      events.forEach((evt) => window.removeEventListener(evt, handleActivity));
      clearInterval(interval);
    };
  }, [currentUser]);

  // Sync WhatsApp config on mount
  useEffect(() => {
    fetch('/api/v1/alerts/config')
      .then((res) => res.json())
      .then((data) => {
        if (data.success && data.phone_number) {
          setWhatsAppPhone(data.phone_number);
          localStorage.setItem('pulse91_whatsapp_phone', data.phone_number);
        } else {
          const saved = localStorage.getItem('pulse91_whatsapp_phone');
          if (saved) setWhatsAppPhone(saved);
        }
      })
      .catch(() => {});
  }, []);

  // Fetch initial data
  useEffect(() => {
    fetchMarketRegime();
    fetchDemat();
    fetchMondayScan();
    fetchAutotraderStatus();
    handleScanIndex('NIFTY_AUTO');

    // Connect WebSocket (Pure Market Ticker & Regime Broadcast)
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.hostname === 'localhost' ? 'localhost:8000' : window.location.host;
    let ws = null;
    try {
      ws = new WebSocket(`${protocol}//${host}/ws`);
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'TICK_UPDATE') {
            if (msg.market) setMarket((prev) => ({ ...prev, ...msg.market }));
          }
        } catch (e) {}
      };
    } catch (e) {}

    return () => {
      if (ws) ws.close();
    };
  }, []);

  const fetchMarketRegime = async () => {
    try {
      const res = await fetch('/api/v1/scan/regime');
      if (res.ok) {
        const json = await res.json();
        if (json.market) {
          setMarket({
            nifty_50: json.market.nifty_ltp,
            nifty_change_pct: json.market.nifty_change_pct,
            regime: json.market.regime_status,
            fii_dii_cr: json.market.fii_dii_net_flow_cr,
            fii_cr: json.market.fii_cr,
            dii_cr: json.market.dii_cr,
            fii_dii_date: json.market.fii_dii_date,
            nifty_20_ema: json.market.nifty_20_ema,
            nifty_50_ema: json.market.nifty_50_ema,
            adx_14: json.market.adx_14,
            regime_status: json.market.regime_status,
            advances: json.market.advances,
            declines: json.market.declines,
            advance_decline_ratio: json.market.advance_decline_ratio,
            is_market_open: json.market.is_market_open,
            session_status: json.market.session_status
          });
        }
      }
    } catch (e) {
      console.warn('Market regime fetch:', e.message);
    }
  };

  const fetchDemat = async () => {
    try {
      const json = await api.demat.getOverview();
      if (json && json.portfolio) {
        setDemat(json.portfolio);
      }
    } catch (e) {
      console.warn('Demat fetch:', e.message);
    }
  };

  const fetchMondayScan = async (refresh = false) => {
    setIsRefreshingMonday(true);
    try {
      const res = await fetch(`/api/v1/scan/monday-top15?refresh=${refresh}`);
      if (res.ok) {
        const json = await res.json();
        setMondayData(json);
      }
    } catch (e) {
      console.warn('Monday scan error:', e.message);
    } finally {
      setIsRefreshingMonday(false);
    }
  };

  const fetchStockEvaluation = async (symbol, openModal = true) => {
    try {
      setSearchError(null);
      const res = await fetch(`/api/v1/scan/stock/${symbol}`);
      if (res.ok) {
        const json = await res.json();
        if (json.data) {
          setSelectedStock(json.data);
          if (openModal) setIsDeepDiveModalOpen(true);
        }
      } else {
        const errJson = await res.json().catch(() => ({}));
        setSearchError(errJson.detail || `Ticker '${symbol}' not recognized on NSE.`);
        setTimeout(() => setSearchError(null), 5000);
      }
    } catch (e) {
      console.warn('Stock eval error:', e.message);
    }
  };

  const handleScanIndex = async (indexKey) => {
    setIsScanningIndex(true);
    setActiveMainTab('INDEX_SCAN');
    try {
      const res = await fetch(`/api/v1/scan/index?index_key=${indexKey}`);
      if (res.ok) {
        const json = await res.json();
        setIndexScanResult(json);
      }
    } catch (e) {
      console.warn('Index scan error:', e.message);
    } finally {
      setIsScanningIndex(false);
    }
  };

  const filteredIndexRankings = (indexScanResult?.rankings || []).filter((stock) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase().trim();
    return (
      stock.symbol?.toLowerCase().includes(q) ||
      stock.company_name?.toLowerCase().includes(q) ||
      stock.sector?.toLowerCase().includes(q)
    );
  });

  const fetchRecentIpos = async (days = ipoDays, refresh = false) => {
    setIsLoadingIpos(true);
    try {
      const json = await api.scan.getRecentIpos(days, 45, refresh);
      if (json) setIpoData(json);
    } catch (e) {
      console.warn('IPO scan error:', e.message);
    } finally {
      setIsLoadingIpos(false);
    }
  };

  const currentList = activeMainTab === 'INDEX_SCAN'
    ? filteredIndexRankings
    : activeMainTab === 'RECENT_IPOS'
    ? (ipoData?.rankings || [])
    : (mondayData?.picks || []);

  const currentIndex = currentList.findIndex((s) => s.symbol === selectedStock?.symbol);

  const handleNavigateStock = (direction) => {
    if (currentIndex === -1 || currentList.length === 0) return;
    const nextIdx = currentIndex + direction;
    if (nextIdx >= 0 && nextIdx < currentList.length) {
      fetchStockEvaluation(currentList[nextIdx].symbol, true);
    }
  };

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    const query = searchQuery.trim().toUpperCase();
    if (!query) return;

    // Direct routing for Index keywords to the Index Scanner
    const indexAliases = {
      'SMALLCAP': 'NIFTY_SMALLCAP_100',
      'SMALLCAP 100': 'NIFTY_SMALLCAP_100',
      'NIFTY SMALLCAP': 'NIFTY_SMALLCAP_100',
      'NIFTY_SMALLCAP_100': 'NIFTY_SMALLCAP_100',
      'MIDCAP': 'NIFTY_MIDCAP_100',
      'MIDCAP 100': 'NIFTY_MIDCAP_100',
      'NIFTY MIDCAP': 'NIFTY_MIDCAP_100',
      'NIFTY_MIDCAP_100': 'NIFTY_MIDCAP_100',
      'NIFTY 50': 'NIFTY_50',
      'NIFTY': 'NIFTY_50',
      'NIFTY50': 'NIFTY_50',
      'NIFTY_50': 'NIFTY_50',
      'NEXT 50': 'NIFTY_NEXT_50',
      'NEXT50': 'NIFTY_NEXT_50',
      'NIFTY NEXT 50': 'NIFTY_NEXT_50',
      'NIFTY_NEXT_50': 'NIFTY_NEXT_50',
      'BANK': 'NIFTY_BANK',
      'BANKNIFTY': 'NIFTY_BANK',
      'NIFTY BANK': 'NIFTY_BANK',
      'NIFTY_BANK': 'NIFTY_BANK',
      'IT': 'NIFTY_IT',
      'NIFTY IT': 'NIFTY_IT',
      'NIFTY_IT': 'NIFTY_IT',
      'AUTO': 'NIFTY_AUTO',
      'NIFTY AUTO': 'NIFTY_AUTO',
      'NIFTY_AUTO': 'NIFTY_AUTO',
      'PHARMA': 'NIFTY_PHARMA',
      'NIFTY PHARMA': 'NIFTY_PHARMA',
      'NIFTY_PHARMA': 'NIFTY_PHARMA',
      'METAL': 'NIFTY_METAL',
      'NIFTY METAL': 'NIFTY_METAL',
      'NIFTY_METAL': 'NIFTY_METAL',
      'FMCG': 'NIFTY_FMCG',
      'NIFTY FMCG': 'NIFTY_FMCG',
      'NIFTY_FMCG': 'NIFTY_FMCG',
    };

    if (indexAliases[query]) {
      const targetIndex = indexAliases[query];
      setSelectedIndex(targetIndex);
      setActiveMainTab('INDEX_SCAN');
      handleScanIndex(targetIndex);
      return;
    }

    // Direct Stock Ticker Deep-Dive
    fetchStockEvaluation(query, true);
  };

  const handleDisconnectBroker = async () => {
    try {
      const res = await fetch('/api/v1/demat/disconnect', { method: 'POST' });
      if (res.ok) {
        fetchDemat();
      }
    } catch (e) {}
  };

  const handleResetSandbox = async () => {
    try {
      const res = await api.demat.resetSandbox();
      if (res && res.success) {
        fetchDemat();
        fetchAutotraderStatus();
      }
    } catch (e) {}
  };

  const handleConfirmOrder = async (orderPayload) => {
    try {
      const data = await api.trade.placeOrder(orderPayload);
      if (data.success) {
        fetchDemat();
        fetchAutotraderStatus();
        const price = data.order?.price || orderPayload.price;
        setOrderToast({
          type: 'BUY',
          symbol: orderPayload.symbol,
          quantity: orderPayload.quantity,
          price: price,
          targetPrice: orderPayload.target_price,
          slPrice: orderPayload.sl_price,
          message: `Order Filled: BUY ${orderPayload.quantity} ${orderPayload.symbol} @ ₹${price?.toFixed(2)}`
        });
        setTimeout(() => setOrderToast(null), 8000);
        return {
          success: true,
          order_id: data.order?.order_id,
          broker: demat?.broker || 'SANDBOX DEMAT',
          price: price
        };
      } else {
        return { success: false, detail: data.detail || 'Execution failed' };
      }
    } catch (e) {
      return { success: false, detail: e.message || 'Execution error' };
    }
  };

  const handleExitPosition = async (symbol) => {
    try {
      const data = await api.trade.exitPosition(symbol);
      if (data.success) {
        fetchDemat();
        fetchAutotraderStatus();
        setOrderToast({
          type: 'EXIT',
          symbol,
          message: `Position Squared Off: Sold ${symbol} at Market Price`
        });
        setTimeout(() => setOrderToast(null), 6000);
      } else {
        setOrderToast({
          type: 'EXIT',
          symbol,
          message: `Square-off Failed: ${data.detail || 'Could not exit position'}`
        });
        setTimeout(() => setOrderToast(null), 6000);
      }
    } catch (e) {
      setOrderToast({
        type: 'EXIT',
        symbol,
        message: `Square-off Error: ${e.message}`
      });
      setTimeout(() => setOrderToast(null), 6000);
    }
  };

  const fetchAutotraderStatus = async () => {
    try {
      const json = await api.trade.getAutotraderStatus();
      if (json) {
        setAutotrader(json);
      }
    } catch (e) {}
  };

  const handleToggleAutotrader = async () => {
    try {
      const isCurrentlyActive = autotrader?.is_active ?? false;
      const json = await api.trade.toggleAutotrader(!isCurrentlyActive);
      if (json && json.status) {
        setAutotrader(json.status);
        const isNowActive = json.status?.is_active ?? json.is_active;
        setOrderToast({
          type: isNowActive ? 'BUY' : 'EXIT',
          message: isNowActive
            ? '🤖 Auto-Trader Daemon ACTIVATED: Monitoring breakout pivots, dynamic ATR Targets & Stop-Losses'
            : '⏸️ Auto-Trader Daemon PAUSED: Autonomous order execution is on hold'
        });
        setTimeout(() => setOrderToast(null), 5000);
      }
    } catch (e) {}
  };

  const handleRunAutotraderCycle = async () => {
    try {
      const json = await api.trade.runAutotraderCycle();
      if (json && json.status) {
        setAutotrader(json.status);
        fetchDemat();
        const events = json.events || [];
        setOrderToast({
          type: 'BUY',
          message: events.length > 0
            ? `⚡ Auto-Trader Cycle: ${events.length} position action(s) executed!`
            : '⚡ Auto-Trader Evaluation Cycle Completed: All positions safely monitored'
        });
        setTimeout(() => setOrderToast(null), 5000);
      }
    } catch (e) {}
  };

  const handleSendWhatsApp = async (symbol, phone) => {
    try {
      await fetch('/api/v1/alerts/whatsapp/send', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol, phone_number: phone })
      });
      setIsWhatsAppModalOpen(false);
    } catch (e) {}
  };

  return (
    <div className="min-h-screen bg-[#080b11] text-gray-100 flex flex-col font-sans overflow-x-hidden">
      {/* 1. Header Navbar */}
      <HeaderNavbar
        market={market}
        demat={demat}
        whatsAppPhone={whatsAppPhone}
        onOpenWhatsAppModal={() => setIsWhatsAppConfigOpen(true)}
        onOpenDemat={() => setIsDematModalOpen(true)}
        onOpenConnectBroker={() => {
          if (!currentUser) {
            setIsAuthModalOpen(true);
          } else {
            setIsConnectBrokerOpen(true);
          }
        }}
        onOpenNiftyChart={() => setIsNiftyChartOpen(true)}
        currentUser={currentUser}
        onOpenAuthModal={() => setIsAuthModalOpen(true)}
      />

      {/* Floating Order Execution Toast */}
      {orderToast && (
        <div className="fixed top-16 right-6 z-50 animate-bounce-in max-w-md w-full bg-[#0d1626] border border-emerald-500/50 shadow-2xl rounded-xl p-4 flex items-start gap-3 backdrop-blur-md">
          <div className={`p-2 rounded-lg shrink-0 ${orderToast.type === 'BUY' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-blue-500/20 text-blue-400'}`}>
            <CheckCircle2 className="w-5 h-5" />
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center justify-between">
              <span className="font-bold text-white text-xs uppercase tracking-wide">
                {orderToast.type === 'BUY' ? 'Order Executed & Filled' : 'Position Squared Off'}
              </span>
              <button onClick={() => setOrderToast(null)} className="text-gray-400 hover:text-white text-xs">✕</button>
            </div>
            <p className="text-xs text-emerald-300 font-mono mt-1 font-semibold">{orderToast.message}</p>
            {orderToast.targetPrice && (
              <div className="flex items-center gap-2 mt-1.5 text-[10px] font-mono text-gray-300">
                <span className="bg-[#121c2e] px-1.5 py-0.5 rounded border border-[#22334e] text-emerald-400">
                  Target: ₹{orderToast.targetPrice.toFixed(2)}
                </span>
                <span className="bg-[#121c2e] px-1.5 py-0.5 rounded border border-[#22334e] text-rose-400">
                  SL: ₹{orderToast.slPrice.toFixed(2)}
                </span>
                <span className="text-gray-400 ml-auto">Auto-Trader Active</span>
              </div>
            )}
            <div className="mt-2 flex items-center justify-between pt-1.5 border-t border-[#1e2a3f] text-[10px]">
              <span className="text-gray-400">Status: In Demat Portfolio</span>
              <button
                onClick={() => {
                  setActiveMainTab('PORTFOLIO_POSITIONS');
                  setOrderToast(null);
                }}
                className="text-blue-400 hover:text-blue-300 font-semibold underline flex items-center gap-1 cursor-pointer"
              >
                Go to Demat ➜
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 2. On-Demand Index Scanner Toolbar */}
      <IndexScannerBar
        selectedIndex={selectedIndex}
        onSelectIndex={(key) => {
          setSelectedIndex(key);
          handleScanIndex(key);
        }}
        onScanIndex={handleScanIndex}
        isScanning={isScanningIndex}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onSearchSubmit={handleSearchSubmit}
        onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
      />

      {/* Search Error Notification Banner */}
      {searchError && (
        <div className="w-full max-w-[1850px] mx-auto px-3 sm:px-6 pt-3">
          <div className="bg-amber-500/15 border border-amber-500/40 text-amber-300 px-4 py-2.5 rounded-lg flex items-center justify-between text-xs">
            <div className="flex items-center gap-2">
              <span className="font-bold uppercase tracking-wider bg-amber-500/30 px-1.5 py-0.5 rounded text-[10px]">NSE Notice</span>
              <span>{searchError}</span>
            </div>
            <button onClick={() => setSearchError(null)} className="text-amber-400 hover:text-white font-bold ml-4">✕</button>
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <main className="flex-1 w-full min-w-0 max-w-[1850px] mx-auto p-3 sm:p-5 md:p-6 space-y-6">
        {/* Collapsible AI Market Pulse Brief (Collapsed by default, zero clutter) */}
        <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl overflow-hidden">
          <button
            type="button"
            onClick={() => {
              const next = !isBriefOpen;
              setIsBriefOpen(next);
              if (next && !marketBrief) fetchMarketBrief(false);
            }}
            className="w-full px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-[#101624] transition-colors cursor-pointer text-left"
          >
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-white">
                <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
                AI Market Pulse
              </span>
              {(() => {
                const badge = marketBrief?.regime_badge || market?.regime_status || market?.regime;
                if (!badge) return null;
                const upper = String(badge).toUpperCase();
                const isBull = upper.includes('BULL') || upper.includes('RISK_ON');
                const isBear = upper.includes('DEFENSIVE') || upper.includes('RISK_OFF') || upper.includes('BEAR');
                return (
                  <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase ${
                    isBull
                      ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                      : isBear
                      ? 'bg-red-500/15 text-red-400 border border-red-500/30'
                      : 'bg-amber-500/15 text-amber-400 border border-amber-500/30'
                  }`}>
                    {badge}
                  </span>
                );
              })()}
              <div className="hidden sm:flex items-center gap-2 text-[11px] font-mono text-gray-400">
                {(() => {
                  const netFlow = market?.fii_dii_net_flow_cr ?? market?.fii_dii_cr;
                  const adv = market?.advances;
                  const dec = market?.declines;
                  const hasFlow = netFlow !== undefined && netFlow !== null;
                  const hasBreadth = adv !== undefined && dec !== undefined && (adv > 0 || dec > 0);
                  if (!hasFlow && !hasBreadth) {
                    return <span>{marketBrief?.market_tone || 'Dalal Street macro, FII/DII flow & sector leadership brief'}</span>;
                  }
                  return (
                    <>
                      {hasFlow && (
                        <span className="px-2 py-0.5 rounded bg-[#111827] border border-[#1e293b] text-gray-300">
                          FII/DII Net:{' '}
                          <span className={Number(netFlow) >= 0 ? 'text-emerald-400 font-semibold' : 'text-red-400 font-semibold'}>
                            {Number(netFlow) >= 0 ? '+' : ''}₹{Number(netFlow).toLocaleString('en-IN', { maximumFractionDigits: 0 })} Cr
                          </span>
                        </span>
                      )}
                      {hasBreadth && (
                        <span className="px-2 py-0.5 rounded bg-[#111827] border border-[#1e293b] text-gray-300">
                          NSE Breadth:{' '}
                          <span className="text-emerald-400 font-semibold">{adv}↑</span>
                          <span className="text-gray-500 mx-1">/</span>
                          <span className="text-red-400 font-semibold">{dec}↓</span>
                        </span>
                      )}
                    </>
                  );
                })()}
              </div>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-gray-400 font-mono shrink-0">
              <span className="hidden md:inline">{isBriefOpen ? 'Collapse' : 'Read Brief'}</span>
              {isBriefOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            </div>
          </button>

          {isBriefOpen && (
            <div className="px-4 pb-4 pt-2 border-t border-[#182134] space-y-3">
              {isBriefLoading && !marketBrief ? (
                <div className="py-3 flex items-center gap-2 text-xs font-mono text-gray-400">
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-emerald-400" />
                  <span>Synthesizing NIFTY regime, FII/DII flows & Top 15 leadership...</span>
                </div>
              ) : marketBrief ? (
                <>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs leading-relaxed">
                    <div className="bg-[#090d16] border border-[#192236] rounded-lg p-3">
                      <span className="text-emerald-400 font-semibold text-[11px] block mb-1">Market Tone</span>
                      <p className="text-gray-300">{marketBrief.market_tone}</p>
                    </div>
                    <div className="bg-[#090d16] border border-[#192236] rounded-lg p-3">
                      <span className="text-cyan-400 font-semibold text-[11px] block mb-1">Institutional FII/DII Flow</span>
                      <p className="text-gray-300">{marketBrief.flow_takeaway}</p>
                    </div>
                    <div className="bg-[#090d16] border border-[#192236] rounded-lg p-3">
                      <span className="text-amber-400 font-semibold text-[11px] block mb-1">Focus Sectors & Leaders</span>
                      <p className="text-gray-300">{marketBrief.focus_sectors}</p>
                    </div>
                  </div>
                  <div className="flex items-center justify-between text-[10px] font-mono text-gray-500">
                    <span>Engine: {marketBrief.provider} {marketBrief.cached ? '• Cached (1h)' : ''}</span>
                    <button
                      type="button"
                      onClick={() => fetchMarketBrief(true)}
                      disabled={isBriefLoading}
                      className="flex items-center gap-1 text-gray-300 hover:text-white cursor-pointer disabled:opacity-50"
                    >
                      <RefreshCw className={`w-3 h-3 ${isBriefLoading ? 'animate-spin text-emerald-400' : ''}`} />
                      <span>Refresh Brief</span>
                    </button>
                  </div>
                </>
              ) : null}
            </div>
          )}
        </div>

        {/* Top Control Bar: Active Tab (Scanner vs Monday Watchlist) */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1b2336] pb-3">
          <div className="w-full lg:w-auto flex items-center gap-2 overflow-x-auto no-scrollbar py-0.5">
            <button
              onClick={() => setActiveMainTab('MONDAY_WATCHLIST')}
              className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap shrink-0 ${
                activeMainTab === 'MONDAY_WATCHLIST'
                  ? 'bg-emerald-500/20 border border-emerald-500/60 text-emerald-300 shadow-md'
                  : 'bg-[#121724] border border-[#1e2638] text-gray-400 hover:text-white hover:bg-[#182133]'
              }`}
            >
              <Calendar className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="sm:hidden">Monday Top 15</span>
              <span className="hidden sm:inline">Monday 08:00 AM Watchlist (Top 15)</span>
            </button>

            <button
              onClick={() => {
                setActiveMainTab('INDEX_SCAN');
                if (!indexScanResult) handleScanIndex(selectedIndex);
              }}
              className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap shrink-0 ${
                activeMainTab === 'INDEX_SCAN'
                  ? 'bg-emerald-500/20 border border-emerald-500/60 text-emerald-300 shadow-md'
                  : 'bg-[#121724] border border-[#1e2638] text-gray-400 hover:text-white hover:bg-[#182133]'
              }`}
            >
              <Zap className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="sm:hidden">Index Scanner</span>
              <span className="hidden sm:inline">On-Demand Index Scanner</span>
              {indexScanResult && (
                <span className="text-[10px] bg-emerald-500/20 text-emerald-400 px-2 py-0.5 rounded-full font-mono">
                  {indexScanResult.index_name}
                </span>
              )}
            </button>

            <button
              onClick={() => setActiveMainTab('PORTFOLIO_POSITIONS')}
              className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap shrink-0 ${
                activeMainTab === 'PORTFOLIO_POSITIONS'
                  ? 'bg-emerald-500/20 border border-emerald-500/60 text-emerald-300 shadow-md'
                  : 'bg-[#121724] border border-[#1e2638] text-gray-400 hover:text-white hover:bg-[#182133]'
              }`}
            >
              <Briefcase className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="sm:hidden">Positions ({((demat?.holdings?.length || 0) + (demat?.positions?.length || 0))})</span>
              <span className="hidden sm:inline">Positions & Demat ({((demat?.holdings?.length || 0) + (demat?.positions?.length || 0))})</span>
              {autotrader?.is_active && (
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse ml-0.5 shrink-0" title="Auto-Trader Active"></span>
              )}
            </button>

            <button
              onClick={() => {
                setActiveMainTab('RECENT_IPOS');
                if (!ipoData) fetchRecentIpos(ipoDays, false);
              }}
              className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap shrink-0 cursor-pointer ${
                activeMainTab === 'RECENT_IPOS'
                  ? 'bg-emerald-500/20 border border-emerald-500/60 text-emerald-300 shadow-md'
                  : 'bg-[#121724] border border-[#1e2638] text-gray-400 hover:text-white hover:bg-[#182133]'
              }`}
            >
              <Rocket className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="sm:hidden">IPOs</span>
              <span className="hidden sm:inline">IPO Tracker</span>
            </button>
          </div>

          {(activeMainTab === 'MONDAY_WATCHLIST' || activeMainTab === 'INDEX_SCAN' || activeMainTab === 'RECENT_IPOS') && (
            <div className="text-[11px] text-emerald-400/90 font-mono hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
              <span>Live NSE Feed</span>
            </div>
          )}
        </div>

        {/* 1. Monday 08:00 AM Top 15 Master Watchlist (Full Width, Crisp & Spacious) */}
        {activeMainTab === 'MONDAY_WATCHLIST' && (
          <MondayTop15Panel
            mondayData={mondayData}
            searchQuery={searchQuery}
            onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
            onOpenWhatsApp={(stock) => {
              setWhatsAppModalStock(stock);
              setIsWhatsAppModalOpen(true);
            }}
            onOpenOrder={(stock) => {
              setOrderModalStock(stock);
              setIsOrderModalOpen(true);
            }}
            onRefreshMonday={() => fetchMondayScan(true)}
            isRefreshing={isRefreshingMonday}
            selectedSymbol={selectedStock?.symbol}
          />
        )}

        {/* 2. On-Demand Scanned Index Constituents Table (Full Width) */}
        {activeMainTab === 'INDEX_SCAN' && (
          <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-5 mb-6">
            <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 pb-4 border-b border-[#1b2336]">
              <div>
                <div className="flex items-center gap-2">
                  <span className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                    <Layers className="w-4 h-4" />
                  </span>
                  <h2 className="text-base font-bold text-white tracking-tight">
                    {indexScanResult?.index_name || selectedIndex} — On-Demand Live Scan
                  </h2>
                  <span className="text-[11px] font-mono bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 px-2 py-0.5 rounded-full font-semibold">
                    {indexScanResult?.total_constituents || 0} Constituents
                  </span>
                </div>
                <p className="text-xs text-gray-400 mt-1">
                  {indexScanResult?.description || 'Instant 5-pillar quant scanning across this sector index.'}
                </p>
              </div>

              {/* Compact Summary Pill & Re-run Scan (Matches Monday Watchlist) */}
              <div className="flex items-center gap-3">
                {indexScanResult?.summary && (
                  <div className="hidden sm:flex items-center gap-2 text-xs text-gray-400 bg-[#121724] px-3 py-1.5 rounded-lg border border-[#1d2638]">
                    <span className="font-semibold text-gray-300">Summary:</span>
                    <span className="text-emerald-400 font-medium font-mono">
                      Strong Buy {indexScanResult.summary.strong_buy_count}
                    </span>
                    <span className="text-gray-600">•</span>
                    <span className="text-cyan-400 font-medium font-mono">
                      Momentum {indexScanResult.summary.momentum_buy_count}
                    </span>
                    <span className="text-gray-600">•</span>
                    <span className="text-white font-medium font-mono">
                      Avg {indexScanResult.summary.average_confluence_score}
                    </span>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => handleScanIndex(selectedIndex, true)}
                  disabled={isScanningIndex}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 transition-colors disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isScanningIndex ? 'animate-spin text-emerald-400' : ''}`} />
                  <span>{isScanningIndex ? 'Scanning...' : 'Re-run Scan'}</span>
                </button>
              </div>
            </div>

            {isScanningIndex ? (
              <div className="py-12 flex flex-col items-center justify-center gap-3 text-emerald-400">
                <RefreshCw className="w-6 h-6 animate-spin" />
                <span className="text-xs font-mono">Running 5-Pillar Confluence Engine on {selectedIndex}...</span>
              </div>
            ) : (
              <ScannerTable
                stocks={filteredIndexRankings}
                selectedSymbol={selectedStock?.symbol}
                onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
                onBuyStock={(stock) => {
                  setOrderModalStock(stock);
                  setIsOrderModalOpen(true);
                }}
                emptyMessage={`No stocks matching "${searchQuery}" found in ${indexScanResult?.index_name || selectedIndex}.`}
                useWeeklyRank={false}
              />
            )}
          </div>
        )}

        {/* 4. Recent NSE IPOs (Last 1 Year) */}
        {activeMainTab === 'RECENT_IPOS' && (
          <RecentIposPanel
            ipoData={ipoData}
            ipoDays={ipoDays}
            isLoading={isLoadingIpos}
            searchQuery={searchQuery}
            selectedSymbol={selectedStock?.symbol}
            onChangeDays={(d) => {
              setIpoDays(d);
              fetchRecentIpos(d, false);
            }}
            onRefresh={() => fetchRecentIpos(ipoDays, true)}
            onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
            onBuyStock={(stock) => {
              setOrderModalStock(stock);
              setIsOrderModalOpen(true);
            }}
          />
        )}

        {/* 3. Open Positions & Demat Portfolio with SELL Actions */}
        {activeMainTab === 'PORTFOLIO_POSITIONS' && (
          <PortfolioPositionsPanel
            demat={demat}
            searchQuery={searchQuery}
            autotrader={autotrader}
            whatsAppPhone={whatsAppPhone}
            onOpenWhatsAppModal={() => setIsWhatsAppConfigOpen(true)}
            onToggleAutotrader={handleToggleAutotrader}
            onRunCycle={handleRunAutotraderCycle}
            onExitPosition={handleExitPosition}
            onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
          />
        )}
      </main>

      {/* Stock Deep-Dive Modal Drawer (Opens on click, zero scrolling required) */}
      {isDeepDiveModalOpen && selectedStock && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto">
          <div className="relative w-full max-w-5xl max-h-[92vh] overflow-y-auto rounded-2xl">
            <StockConfluenceCard
              stockData={selectedStock}
              dematMode={demat?.mode}
              holding={
                demat?.holdings?.find((h) => h.symbol === selectedStock.symbol) ||
                demat?.positions?.find((p) => p.symbol === selectedStock.symbol) ||
                null
              }
              onExitPosition={handleExitPosition}
              onExecuteOrder={(stock) => {
                setOrderModalStock(stock);
                setIsOrderModalOpen(true);
              }}
              onOpenWhatsApp={(stock) => {
                setWhatsAppModalStock(stock);
                setIsWhatsAppModalOpen(true);
              }}
              onClose={() => setIsDeepDiveModalOpen(false)}
              onPrev={() => handleNavigateStock(-1)}
              onNext={() => handleNavigateStock(1)}
              hasPrev={currentIndex > 0}
              hasNext={currentIndex < currentList.length - 1}
            />
          </div>
        </div>
      )}

      {/* Modals */}
      <DematPortfolioModal
        isOpen={isDematModalOpen}
        onClose={() => setIsDematModalOpen(false)}
        portfolio={demat}
        onExitPosition={handleExitPosition}
        onResetSandbox={handleResetSandbox}
        onOpenConnectBroker={() => {
          setIsDematModalOpen(false);
          if (!currentUser) {
            setIsAuthModalOpen(true);
          } else {
            setIsConnectBrokerOpen(true);
          }
        }}
        onDisconnectBroker={handleDisconnectBroker}
      />

      <ConnectBrokerModal
        isOpen={isConnectBrokerOpen}
        onClose={() => setIsConnectBrokerOpen(false)}
        activeBroker={demat?.broker || 'Groww'}
        activeMode={demat?.mode || 'SANDBOX'}
        currentUser={currentUser}
        onOpenAuthModal={() => {
          setIsConnectBrokerOpen(false);
          setIsAuthModalOpen(true);
        }}
        onConnected={async () => {
          await fetchDemat();
        }}
        onDisconnect={async () => {
          await fetchDemat();
        }}
      />

      <OrderExecutionModal
        isOpen={isOrderModalOpen}
        onClose={() => setIsOrderModalOpen(false)}
        stock={orderModalStock}
        onConfirmOrder={handleConfirmOrder}
        availableCash={demat?.available_cash ?? 0}
        dematMode={demat?.mode || 'SANDBOX'}
        brokerName={demat?.broker || 'Broker'}
        onViewDemat={() => setActiveMainTab('PORTFOLIO_POSITIONS')}
      />

      <WhatsAppPreviewModal
        isOpen={isWhatsAppModalOpen}
        onClose={() => setIsWhatsAppModalOpen(false)}
        stock={whatsAppModalStock}
        onSendWhatsApp={handleSendWhatsApp}
      />

      <AlertConfigModal
        isOpen={isWhatsAppConfigOpen}
        onClose={() => setIsWhatsAppConfigOpen(false)}
        currentPhone={whatsAppPhone}
        onUpdatePhone={(phone) => setWhatsAppPhone(phone)}
      />

      <NiftyIndexChartModal
        isOpen={isNiftyChartOpen}
        onClose={() => setIsNiftyChartOpen(false)}
        market={market}
      />

      <AuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
        user={currentUser}
        onAuthSuccess={(u) => {
          setCurrentUser(u);
          fetchDemat();
        }}
      />

      {/* Footer */}
      <footer className="border-t border-[#1b2336] bg-[#0b0f19] py-3 px-4 text-center text-xs text-gray-500 font-mono">
        PULSE91 DALAL STREET QUANT TERMINAL • SEBI REGISTERED BROKER GATEWAY • 5-PILLAR REJECTION MATRIX
      </footer>
    </div>
  );
}
