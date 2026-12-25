import React, { useState, useEffect, useRef, lazy, Suspense } from 'react';
import HeaderNavbar from './components/HeaderNavbar';
import IndexScannerBar from './components/IndexScannerBar';
import MondayTop15Panel from './components/MondayTop15Panel';
import ScannerTable from './components/ScannerTable';
const StockConfluenceCard = lazy(() => import('./components/StockConfluenceCard'));
const DematPortfolioModal = lazy(() => import('./components/DematPortfolioModal'));
const OrderExecutionModal = lazy(() => import('./components/OrderExecutionModal'));
const WhatsAppPreviewModal = lazy(() => import('./components/WhatsAppPreviewModal'));
const AlertConfigModal = lazy(() => import('./components/AlertConfigModal'));
const ConnectBrokerModal = lazy(() => import('./components/ConnectBrokerModal'));
const NiftyIndexChartModal = lazy(() => import('./components/NiftyIndexChartModal'));
const PortfolioPositionsPanel = lazy(() => import('./components/PortfolioPositionsPanel'));
const RecentIposPanel = lazy(() => import('./components/RecentIposPanel'));
const AuthModal = lazy(() => import('./components/AuthModal'));
const CommandPalette = lazy(() => import('./components/CommandPalette'));
import { Tabs, TabsList, TabsTrigger } from './components/ui/tabs';
import { Badge } from './components/ui/badge';
import {
  getCurrentUser,
  onAuthStateChange,
  signOut,
  touchActivity,
  isSessionExpiredByInactivity
} from './services/supabaseAuth';
import { api, apiUrl, getWsUrl } from './services/api';
import { formatINR, formatBuyZone, formatHorizon } from './utils/formatters';
import { Layers, ArrowUpRight, TrendingUp, Calendar, Zap, RefreshCw, BarChart2, Columns, Rows, Eye, Briefcase, ShoppingCart, CheckCircle2, Sparkles, ChevronDown, ChevronUp, Rocket, Star, Sun, Moon, Command as CommandIcon, Loader2, X, AlertCircle } from 'lucide-react';

function getNextNseOpenLabel() {
  try {
    const now = new Date();
    const istParts = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Kolkata',
      weekday: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(now);
    const get = (type) => istParts.find((p) => p.type === type)?.value;
    const dayMap = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
    const dow = dayMap[get('weekday')] ?? now.getDay();
    const hour = Number(get('hour') ?? 0);
    const minute = Number(get('minute') ?? 0);
    const nowMins = hour * 60 + minute;
    const openMins = 9 * 60 + 15;

    let daysAhead = 0;
    if (dow === 6) daysAhead = 2; // Sat -> Mon
    else if (dow === 0) daysAhead = 1; // Sun -> Mon
    else if (nowMins >= openMins) {
      daysAhead = dow === 5 ? 3 : 1; // Fri after open -> Mon, else tomorrow
    }
    const diffMins = daysAhead * 1440 + (openMins - nowMins);
    const h = Math.floor(diffMins / 60);
    const m = diffMins % 60;
    return h >= 24 ? `Opens Mon 09:15 IST` : `Opens in ${h}h ${String(m).padStart(2, '0')}m`;
  } catch {
    return 'Opens 09:15 IST';
  }
}

export default function App() {
  const [market, setMarket] = useState(null);
  const [demat, setDemat] = useState(null);
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem('pulse91_theme');
      return saved === 'light' || saved === 'dark' ? saved : 'dark';
    } catch {
      return 'dark';
    }
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem('pulse91_theme', theme);
    } catch {}
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'light' ? '#0F1B2D' : '#080c14');
  }, [theme]);

  const toggleTheme = () => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'));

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
  const [liveIpos, setLiveIpos] = useState(null);
  const [isLoadingLiveIpos, setIsLoadingLiveIpos] = useState(false);
  const [ipoSubTab, setIpoSubTab] = useState('LISTED');
  const [watchlistItems, setWatchlistItems] = useState([]);
  const [isLoadingWatchlist, setIsLoadingWatchlist] = useState(false);
  const [layoutMode, setLayoutMode] = useState('SPLIT_SCREEN'); // 'SPLIT_SCREEN' or 'STACKED'
  const [autotrader, setAutotrader] = useState(null);

  // Modals
  const [isDematModalOpen, setIsDematModalOpen] = useState(false);
  const [isConnectBrokerOpen, setIsConnectBrokerOpen] = useState(false);
  const [isNiftyChartOpen, setIsNiftyChartOpen] = useState(false);
  const [chartIndexKey, setChartIndexKey] = useState('NIFTY_50');
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false);
  const [orderModalStock, setOrderModalStock] = useState(null);
  const [isWhatsAppModalOpen, setIsWhatsAppModalOpen] = useState(false);
  const [whatsAppModalStock, setWhatsAppModalStock] = useState(null);
  const [isWhatsAppConfigOpen, setIsWhatsAppConfigOpen] = useState(false);
  const [whatsAppPhone, setWhatsAppPhone] = useState(localStorage.getItem('pulse91_whatsapp_phone') || '');
  const [isDeepDiveModalOpen, setIsDeepDiveModalOpen] = useState(false);
  const [isLoadingStock, setIsLoadingStock] = useState(false);
  const [loadingStockSymbol, setLoadingStockSymbol] = useState(null);
  const [stockLoadError, setStockLoadError] = useState(null);
  const [orderToast, setOrderToast] = useState(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [currentUser, setCurrentUser] = useState(null);
  const [marketBrief, setMarketBrief] = useState(null);
  const [isBriefOpen, setIsBriefOpen] = useState(false);
  const [isBriefLoading, setIsBriefLoading] = useState(false);
  const [briefError, setBriefError] = useState(null);
  const [isCommandOpen, setIsCommandOpen] = useState(false);
  const [nextOpenLabel, setNextOpenLabel] = useState(() => getNextNseOpenLabel());

  useEffect(() => {
    const timer = setInterval(() => setNextOpenLabel(getNextNseOpenLabel()), 60000);
    return () => clearInterval(timer);
  }, []);

  const fetchMarketBrief = async (refresh = false) => {
    setIsBriefLoading(true);
    setBriefError(null);
    try {
      const data = await api.scan.getMarketBrief(refresh);
      if (data?.success) {
        setMarketBrief(data);
      } else {
        setBriefError(data?.detail || 'AI Market Brief is temporarily unavailable.');
      }
    } catch (err) {
      setBriefError(err?.message || 'Unable to fetch AI Market Brief.');
    } finally {
      setIsBriefLoading(false);
    }
  };

  const lastAuthUserIdRef = useRef(undefined);
  const dematInFlightRef = useRef(null);
  const [isLoadingDemat, setIsLoadingDemat] = useState(false);

  // Sync Auth session on mount
  useEffect(() => {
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
    const authSub = onAuthStateChange((event, session) => {
      const nextUid = session?.user?.id || null;
      if (session?.user) touchActivity();
      setCurrentUser(session?.user || null);
      if (
        (event === 'SIGNED_IN' || event === 'SIGNED_OUT') &&
        lastAuthUserIdRef.current !== undefined &&
        lastAuthUserIdRef.current !== nextUid
      ) {
        fetchDemat();
      }
      lastAuthUserIdRef.current = nextUid;
    });
    return () => authSub?.data?.subscription?.unsubscribe();
  }, []);

  // Global Cmd/Ctrl+K shortcut opens Command Palette
  useEffect(() => {
    const handleGlobalCmdK = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setIsCommandOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', handleGlobalCmdK);
    return () => window.removeEventListener('keydown', handleGlobalCmdK);
  }, []);

  const closeDeepDiveModal = () => {
    if (stockAbortRef.current) {
      stockAbortRef.current.abort();
      stockAbortRef.current = null;
    }
    setIsDeepDiveModalOpen(false);
    setSelectedStock(null);
    setIsLoadingStock(false);
    setLoadingStockSymbol(null);
    setStockLoadError(null);
  };

  const closeOverlayModals = () => {
    setIsOrderModalOpen(false);
    setIsWhatsAppModalOpen(false);
    setIsWhatsAppConfigOpen(false);
    setIsDematModalOpen(false);
    setIsConnectBrokerOpen(false);
    setIsNiftyChartOpen(false);
    setIsAuthModalOpen(false);
  };

  // Close topmost modal on Escape (CommandPalette handles its own Escape first)
  useEffect(() => {
    if (!isDeepDiveModalOpen && !isOrderModalOpen) return;
    const handleKeyDown = (e) => {
      if (e.key !== 'Escape' || isCommandOpen) return;
      if (isOrderModalOpen) {
        setIsOrderModalOpen(false);
      } else if (isDeepDiveModalOpen && !isWhatsAppModalOpen) {
        closeDeepDiveModal();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isDeepDiveModalOpen, isOrderModalOpen, isWhatsAppModalOpen, isCommandOpen]);

  // Lock background page scroll whenever any modal is open
  useEffect(() => {
    const anyModalOpen = Boolean(
      isDematModalOpen ||
      isConnectBrokerOpen ||
      isNiftyChartOpen ||
      isOrderModalOpen ||
      isWhatsAppModalOpen ||
      isWhatsAppConfigOpen ||
      isDeepDiveModalOpen ||
      isAuthModalOpen ||
      isCommandOpen
    );
    document.documentElement.style.overflow = anyModalOpen ? 'hidden' : '';
    document.body.style.overflow = anyModalOpen ? 'hidden' : '';
    return () => {
      document.documentElement.style.overflow = '';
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
    isAuthModalOpen,
    isCommandOpen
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
    api.alerts.getConfig()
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

    // Connect WebSocket (Pure Market Ticker & Regime Broadcast) with exponential backoff reconnect
    let ws = null;
    let reconnectTimer = null;
    let isUnmounted = false;
    let retryDelay = 2000;

    const connectWs = () => {
      if (isUnmounted) return;
      try {
        ws = new WebSocket(getWsUrl());
        ws.onopen = () => {
          retryDelay = 2000;
        };
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === 'TICK_UPDATE' && msg.market) {
              setMarket((prev) => ({ ...prev, ...msg.market }));
            }
          } catch (e) {}
        };
        ws.onclose = () => {
          if (isUnmounted) return;
          reconnectTimer = setTimeout(connectWs, retryDelay);
          retryDelay = Math.min(retryDelay * 2, 60000);
        };
        ws.onerror = () => {
          if (ws && ws.readyState === WebSocket.OPEN) ws.close();
        };
      } catch (e) {
        if (!isUnmounted) {
          reconnectTimer = setTimeout(connectWs, retryDelay);
          retryDelay = Math.min(retryDelay * 2, 60000);
        }
      }
    };

    const handleVisibilityOrOnline = () => {
      if (document.visibilityState === 'visible' && (!ws || ws.readyState === WebSocket.CLOSED)) {
        if (reconnectTimer) clearTimeout(reconnectTimer);
        retryDelay = 2000;
        connectWs();
      }
    };

    connectWs();
    window.addEventListener('online', handleVisibilityOrOnline);
    document.addEventListener('visibilitychange', handleVisibilityOrOnline);

    return () => {
      isUnmounted = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      window.removeEventListener('online', handleVisibilityOrOnline);
      document.removeEventListener('visibilitychange', handleVisibilityOrOnline);
      if (ws) ws.close();
    };
  }, []);

  const fetchMarketRegime = async () => {
    try {
      const res = await fetch(apiUrl('/api/v1/scan/regime'));
      if (res.ok) {
        const json = await res.json();
        if (json.market) {
          setMarket({
            nifty_50: json.market.nifty_ltp,
            nifty_change_pct: json.market.nifty_change_pct,
            sensex_ltp: json.market.sensex_ltp,
            sensex_change_pct: json.market.sensex_change_pct,
            india_vix: json.market.india_vix,
            india_vix_change_pct: json.market.india_vix_change_pct,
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

  const fetchDemat = () => {
    if (dematInFlightRef.current) return dematInFlightRef.current;
    setIsLoadingDemat(true);
    const p = (async () => {
      try {
        const json = await api.demat.getOverview();
        if (json && json.portfolio) {
          setDemat(json.portfolio);
        }
      } catch (e) {
        console.warn('Demat fetch:', e.message);
      } finally {
        dematInFlightRef.current = null;
        setIsLoadingDemat(false);
      }
    })();
    dematInFlightRef.current = p;
    return p;
  };

  const fetchWatchlist = async () => {
    setIsLoadingWatchlist(true);
    try {
      const res = await api.watchlist.getAll();
      if (res?.success) setWatchlistItems(res.items || []);
    } catch {}
    finally {
      setIsLoadingWatchlist(false);
    }
  };

  useEffect(() => {
    fetchWatchlist();
  }, [currentUser?.id]);

  const watchlistSymbols = watchlistItems.map((i) => i.symbol);

  const handleToggleWatchlist = async (sym) => {
    if (!currentUser) {
      setIsAuthModalOpen(true);
      return;
    }
    const clean = String(sym || '').toUpperCase();
    const exists = watchlistSymbols.includes(clean);
    if (exists) {
      setWatchlistItems((prev) => prev.filter((x) => x.symbol !== clean));
      try {
        await api.watchlist.remove(clean);
      } catch {
        fetchWatchlist();
      }
    } else {
      setWatchlistItems((prev) => [{ symbol: clean, alert_on_pivot: true, alert_on_score: true, min_score: 80 }, ...prev]);
      try {
        await api.watchlist.add({ symbol: clean, alert_on_pivot: true, alert_on_score: true, min_score: 80 });
        fetchWatchlist();
      } catch {
        fetchWatchlist();
      }
    }
  };

  const fetchLiveIpos = async (refresh = false) => {
    setIsLoadingLiveIpos(true);
    try {
      const res = await api.scan.getOpenUpcomingIpos(refresh);
      if (res) {
        setLiveIpos({
          open: res.open || [],
          upcoming: res.upcoming || [],
          source_available: res.source_available !== false
        });
      }
    } catch {
      setLiveIpos((prev) => ({
        open: prev?.open || [],
        upcoming: prev?.upcoming || [],
        source_available: false
      }));
    } finally {
      setIsLoadingLiveIpos(false);
    }
  };

  const fetchMondayScan = async (refresh = false) => {
    setIsRefreshingMonday(true);
    try {
      const res = await fetch(apiUrl(`/api/v1/scan/monday-top15?refresh=${refresh}`));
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

  const stockAbortRef = useRef(null);
  const indexAbortRef = useRef(null);

  const fetchStockEvaluation = async (symbol, openModal = true) => {
    const cleanSym = String(symbol || '').trim().toUpperCase();
    if (!cleanSym) return;
    if (stockAbortRef.current) stockAbortRef.current.abort();
    const controller = new AbortController();
    stockAbortRef.current = controller;
    setSearchError(null);
    setStockLoadError(null);
    setLoadingStockSymbol(cleanSym);
    setIsLoadingStock(true);
    if (openModal) {
      setIsDeepDiveModalOpen(true);
    }
    try {
      const res = await fetch(apiUrl(`/api/v1/scan/stock/${encodeURIComponent(cleanSym)}`), { signal: controller.signal });
      if (res.ok) {
        const json = await res.json();
        if (json.data) {
          const fresh = json.data;
          setSelectedStock(fresh);
          setStockLoadError(null);
          const patchItem = (item) =>
            item?.symbol === fresh.symbol
              ? {
                  ...item,
                  ltp: fresh.ltp ?? item.ltp,
                  day_change_pct: fresh.day_change_pct ?? item.day_change_pct,
                  confluence_score: fresh.confluence_score ?? item.confluence_score,
                  verdict: fresh.verdict ?? item.verdict,
                  conviction_rate: fresh.conviction_rate ?? item.conviction_rate,
                  trade_plan: fresh.trade_plan ?? item.trade_plan,
                }
              : item;
          setIpoData((prev) =>
            prev
              ? {
                  ...prev,
                  rankings: Array.isArray(prev.rankings) ? prev.rankings.map(patchItem) : prev.rankings,
                  recently_listed_7d: Array.isArray(prev.recently_listed_7d)
                    ? prev.recently_listed_7d.map(patchItem)
                    : prev.recently_listed_7d,
                }
              : prev
          );
          setIndexScanResult((prev) =>
            prev && Array.isArray(prev.rankings)
              ? { ...prev, rankings: prev.rankings.map(patchItem) }
              : prev
          );
          setMondayData((prev) =>
            prev && Array.isArray(prev.picks)
              ? { ...prev, picks: prev.picks.map(patchItem) }
              : prev
          );
        } else {
          const msg = `No analysis data returned for '${cleanSym}'.`;
          setStockLoadError(msg);
          if (!openModal) setSearchError(msg);
        }
      } else {
        const errJson = await res.json().catch(() => ({}));
        const msg = errJson.detail || `Ticker '${cleanSym}' not recognized on NSE.`;
        setStockLoadError(msg);
        setSearchError(msg);
        setTimeout(() => setSearchError(null), 5000);
      }
    } catch (e) {
      if (e.name !== 'AbortError') {
        const msg = e.message || `Failed to load analysis for '${cleanSym}'.`;
        setStockLoadError(msg);
        console.warn('Stock eval error:', e.message);
      }
    } finally {
      if (stockAbortRef.current === controller) {
        setIsLoadingStock(false);
      }
    }
  };

  const handleScanIndex = async (indexKey, refresh = false) => {
    if (indexAbortRef.current) indexAbortRef.current.abort();
    const controller = new AbortController();
    indexAbortRef.current = controller;
    setIsScanningIndex(true);
    setActiveMainTab('INDEX_SCAN');
    try {
      const res = await fetch(
        apiUrl(`/api/v1/scan/index?index_key=${encodeURIComponent(indexKey)}${refresh ? '&refresh=true' : ''}`),
        { signal: controller.signal }
      );
      if (res.ok) {
        const json = await res.json();
        setIndexScanResult(json);
      }
    } catch (e) {
      if (e.name !== 'AbortError') {
        console.warn('Index scan error:', e.message);
      }
    } finally {
      if (indexAbortRef.current === controller) {
        setIsScanningIndex(false);
      }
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
    const showInitialSpinner = !ipoData && !refresh;
    if (showInitialSpinner) setIsLoadingIpos(true);
    try {
      const json = await api.scan.getRecentIpos(days, 100, refresh);
      if (json) setIpoData(json);
    } catch (e) {
      console.warn('IPO scan error:', e.message);
    } finally {
      if (showInitialSpinner) setIsLoadingIpos(false);
    }
  };

  useEffect(() => {
    if (activeMainTab !== 'RECENT_IPOS' || !ipoData?.is_refreshing) return;
    const timer = setInterval(() => {
      fetchRecentIpos(ipoDays, false);
    }, 5000);
    return () => clearInterval(timer);
  }, [activeMainTab, ipoData?.is_refreshing, ipoDays]);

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

    // Resolve company names (e.g. "Ather Energy" -> "ATHERENERG") or direct tickers
    if (query.includes(' ')) {
      if (stockAbortRef.current) stockAbortRef.current.abort();
      const controller = new AbortController();
      stockAbortRef.current = controller;
      setSearchError(null);
      setStockLoadError(null);
      setLoadingStockSymbol(query);
      setIsLoadingStock(true);
      setIsDeepDiveModalOpen(true);
      fetch(apiUrl(`/api/v1/scan/search?q=${encodeURIComponent(query)}`), { signal: controller.signal })
        .then((r) => r.json())
        .then((data) => {
          const topSym = data?.stocks?.[0]?.symbol;
          if (topSym) {
            fetchStockEvaluation(topSym, true);
          } else {
            const msg = `No NSE stock found matching "${searchQuery.trim()}".`;
            setStockLoadError(msg);
            setSearchError(msg);
            setIsLoadingStock(false);
          }
        })
        .catch((err) => {
          if (err.name !== 'AbortError') {
            fetchStockEvaluation(query, true);
          }
        });
      return;
    }

    // Direct Stock Ticker Deep-Dive
    fetchStockEvaluation(query, true);
  };

  const handleDisconnectBroker = async () => {
    try {
      const res = await api.demat.disconnectBroker();
      if (res?.success !== false) {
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
        const orderMode = data.order?.mode || demat?.mode || 'SANDBOX';
        const orderStatus = data.order?.status || 'EXECUTED';
        const orderSession = data.order?.order_session || 'LIVE_MARKET';
        const isSubmittedAmo = orderStatus === 'SUBMITTED' || orderSession === 'AMO_PENDING';
        const brokerLabel = orderMode === 'LIVE_DEMAT' ? (demat?.broker || 'LIVE DEMAT') : 'SANDBOX DEMAT';
        setOrderToast({
          type: 'BUY',
          symbol: orderPayload.symbol,
          quantity: orderPayload.quantity,
          price: price,
          targetPrice: orderPayload.target_price,
          slPrice: orderPayload.sl_price,
          message: isSubmittedAmo
            ? `Order Submitted (AMO): BUY ${orderPayload.quantity} ${orderPayload.symbol} @ ₹${price?.toFixed(2)} (${brokerLabel})`
            : `Order Filled: BUY ${orderPayload.quantity} ${orderPayload.symbol} @ ₹${price?.toFixed(2)} (${brokerLabel})`
        });
        setTimeout(() => setOrderToast(null), 8000);
        return {
          success: true,
          order_id: data.order?.order_id,
          order: data.order,
          mode: orderMode,
          status: orderStatus,
          order_session: orderSession,
          sl_status: data.order?.sl_status,
          broker: brokerLabel,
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
      await api.alerts.sendWhatsApp(symbol, phone);
      setIsWhatsAppModalOpen(false);
    } catch (e) {}
  };

  return (
    <div className="min-h-screen bg-[#080b11] text-gray-100 flex flex-col font-sans overflow-x-clip w-full">
      {/* 1. Header Navbar */}
      <HeaderNavbar
        market={market}
        demat={demat}
        isLoadingDemat={isLoadingDemat}
        whatsAppPhone={whatsAppPhone}
        onOpenWhatsAppModal={() => setIsWhatsAppConfigOpen(true)}
        onOpenDemat={() => setIsDematModalOpen(true)}
        onOpenConnectBroker={() => setIsConnectBrokerOpen(true)}
        onOpenNiftyChart={() => {
          setChartIndexKey('NIFTY_50');
          setIsNiftyChartOpen(true);
        }}
        onOpenIndexChart={(key) => {
          setChartIndexKey(key || 'NIFTY_50');
          setIsNiftyChartOpen(true);
        }}
        currentUser={currentUser}
        onOpenAuthModal={() => setIsAuthModalOpen(true)}
        theme={theme}
        onToggleTheme={toggleTheme}
        marketBrief={marketBrief}
        isBriefOpen={isBriefOpen}
        onToggleBrief={() => {
          const next = !isBriefOpen;
          setIsBriefOpen(next);
          if (next && !marketBrief) fetchMarketBrief(false);
        }}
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
                  setSelectedStock(null);
                  setActiveMainTab('PORTFOLIO_POSITIONS');
                  setOrderToast(null);
                  fetchDemat();
                  window.scrollTo({ top: 0, behavior: 'smooth' });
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
        hideIndexChips={activeMainTab !== 'INDEX_SCAN'}
        onOpenCommand={() => setIsCommandOpen(true)}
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
      <main className="flex-1 w-full min-w-0 max-w-[1850px] mx-auto p-3 sm:px-5 sm:py-3 space-y-3 overflow-x-clip">
        {/* Mobile NIFTY & Market Pulse Quick Bar (< xl, where Header middle strip is hidden) */}
        <div className="flex xl:hidden items-center justify-between gap-2 text-[11px]">
          <button
            type="button"
            onClick={() => {
              setChartIndexKey('NIFTY_50');
              setIsNiftyChartOpen(true);
            }}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0c101a] border border-[#1b2336] font-mono min-w-0 cursor-pointer"
          >
            <BarChart2 className="w-3.5 h-3.5 text-blue-400 shrink-0" />
            <span className="text-gray-400 font-semibold shrink-0">NIFTY</span>
            {market?.nifty_50 ? (
              <>
                <span className="font-bold text-white truncate">
                  {Number(market.nifty_50).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </span>
                <span className={`font-semibold shrink-0 ${(market.nifty_change_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                  {(market.nifty_change_pct ?? 0) >= 0 ? '+' : ''}{market.nifty_change_pct}%
                </span>
              </>
            ) : (
              <span className="text-gray-500">—</span>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              const next = !isBriefOpen;
              setIsBriefOpen(next);
              if (next && !marketBrief) fetchMarketBrief(false);
            }}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0c101a] border border-[#1b2336] text-gray-200 font-semibold shrink-0 cursor-pointer"
          >
            <Sparkles className="w-3 h-3 text-blue-400 shrink-0" />
            <span>{formatHorizon(market?.regime_status || market?.regime || 'Pulse')}</span>
            <ChevronDown className={`w-3 h-3 text-gray-400 transition-transform ${isBriefOpen ? 'rotate-180' : ''}`} />
          </button>
        </div>

        {/* Expanded AI Market Pulse Drawer (Only visible when toggled from Header) */}
        {isBriefOpen && (
          <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-3.5 space-y-2.5">
            {isBriefLoading && !marketBrief ? (
              <div className="py-2 flex items-center gap-2 text-xs font-mono text-gray-400">
                <RefreshCw className="w-3.5 h-3.5 animate-spin text-emerald-400" />
                <span>Synthesizing NIFTY regime, FII/DII flows & Top 15 leadership...</span>
              </div>
            ) : marketBrief ? (
              <>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs leading-relaxed">
                  <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5">
                    <span className="text-emerald-400 font-semibold text-[11px] block mb-0.5">Market Tone</span>
                    <p className="text-gray-300">{marketBrief.market_tone}</p>
                  </div>
                  <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5">
                    <span className="text-cyan-400 font-semibold text-[11px] block mb-0.5">Institutional FII/DII Flow</span>
                    <p className="text-gray-300">{marketBrief.flow_takeaway}</p>
                  </div>
                  <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5">
                    <span className="text-amber-400 font-semibold text-[11px] block mb-0.5">Focus Sectors & Leaders</span>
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
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs leading-relaxed">
                <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5">
                  <span className="text-emerald-400 font-semibold text-[11px] block mb-0.5">Market Regime</span>
                  <p className="text-gray-300">
                    NIFTY 50 at {market?.nifty_50 ? `₹${Number(market.nifty_50).toLocaleString('en-IN')}` : '—'} ({formatHorizon(market?.regime_status || market?.regime || 'Neutral')}).
                  </p>
                </div>
                <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5">
                  <span className="text-cyan-400 font-semibold text-[11px] block mb-0.5">Institutional FII/DII Flow</span>
                  <p className="text-gray-300">
                    {market?.fii_dii_cr != null
                      ? `Net institutional flow: ${Number(market.fii_dii_cr) >= 0 ? '+' : ''}₹${Number(market.fii_dii_cr).toLocaleString('en-IN', { maximumFractionDigits: 0 })} Cr.`
                      : 'Institutional FII/DII telemetry syncing.'}
                  </p>
                </div>
                <div className="bg-[#090d16] border border-[#192236] rounded-lg p-2.5 flex items-center justify-between gap-2">
                  <div>
                    <span className="text-amber-400 font-semibold text-[11px] block mb-0.5">AI Narrative</span>
                    <p className="text-gray-400 text-[11px]">{briefError || 'Live brief synthesis unavailable.'}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => fetchMarketBrief(true)}
                    className="px-2.5 py-1 rounded-lg bg-[#161d2d] border border-[#232d42] text-[11px] font-medium text-gray-200 hover:text-white shrink-0 cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Top Control Bar: Active Tab (shadcn/ui Tabs) */}
        <Tabs
          value={activeMainTab}
          onValueChange={(val) => {
            setActiveMainTab(val);
            if (val === 'INDEX_SCAN' && !indexScanResult) handleScanIndex(selectedIndex);
            if (val === 'RECENT_IPOS') {
              if (!ipoData) fetchRecentIpos(ipoDays, false);
              if (!liveIpos) fetchLiveIpos(false);
            }
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
            <TabsList className="w-full lg:w-auto">
              <TabsTrigger value="MONDAY_WATCHLIST">
                <Calendar className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                <span className="sm:hidden">Monday Top 15</span>
                <span className="hidden sm:inline">Monday 08:00 AM Watchlist (Top 15)</span>
              </TabsTrigger>

              <TabsTrigger value="INDEX_SCAN">
                <Zap className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                <span className="sm:hidden">Index Scanner</span>
                <span className="hidden sm:inline">On-Demand Index Scanner</span>
                {indexScanResult && (
                  <Badge variant="info" className="font-mono normal-case px-2 py-0">
                    {indexScanResult.index_name}
                  </Badge>
                )}
              </TabsTrigger>

              <TabsTrigger value="PORTFOLIO_POSITIONS">
                <Briefcase className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                <span className="sm:hidden">Positions ({((demat?.holdings?.length || 0) + (demat?.positions?.length || 0))})</span>
                <span className="hidden sm:inline">Positions & Demat ({((demat?.holdings?.length || 0) + (demat?.positions?.length || 0))})</span>
                {autotrader?.is_active && (
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse ml-0.5 shrink-0" title="Auto-Trader Active"></span>
                )}
              </TabsTrigger>

              <TabsTrigger value="RECENT_IPOS">
                <Rocket className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                <span className="sm:hidden">IPOs</span>
                <span className="hidden sm:inline">IPO Tracker</span>
              </TabsTrigger>

              <TabsTrigger value="WATCHLIST">
                <Star className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                <span className="sm:hidden">Watchlist ({watchlistItems.length})</span>
                <span className="hidden sm:inline">My Watchlist ({watchlistItems.length})</span>
              </TabsTrigger>
            </TabsList>

            {(activeMainTab === 'MONDAY_WATCHLIST' || activeMainTab === 'INDEX_SCAN' || activeMainTab === 'RECENT_IPOS') && (
              <Badge
                variant={market?.is_market_open ? 'success' : 'default'}
                className="font-mono hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 normal-case"
              >
                <span className={`w-1.5 h-1.5 rounded-full ${market?.is_market_open ? 'bg-emerald-400 animate-pulse' : 'bg-gray-400'}`}></span>
                <span>{market?.is_market_open ? 'Live NSE Feed' : 'Last close · 15:30 IST'}</span>
              </Badge>
            )}
          </div>
        </Tabs>

        {/* 1. Monday 08:00 AM Top 15 Master Watchlist */}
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
            selectedSymbol={isDeepDiveModalOpen ? selectedStock?.symbol : null}
            isSandbox={demat?.mode === 'SANDBOX'}
            isMarketOpen={market?.is_market_open}
            watchlistSymbols={watchlistSymbols}
            onToggleWatchlist={handleToggleWatchlist}
          />
        )}

        {/* 2. On-Demand Scanned Index Constituents Table (Full Width) */}
        {activeMainTab === 'INDEX_SCAN' && (
          <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-3.5 sm:p-4 mb-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#1b2336]">
              <div className="flex items-center gap-2 flex-wrap min-w-0">
                <Layers className="w-4 h-4 text-blue-400 shrink-0" />
                <h2 className="text-sm sm:text-base font-bold text-white tracking-tight">
                  {indexScanResult?.index_name || selectedIndex}
                </h2>
                <span className="text-[11px] font-mono bg-blue-500/15 text-blue-300 border border-blue-500/30 px-2 py-0.5 rounded-full font-semibold">
                  {indexScanResult?.total_constituents || 0} Constituents
                </span>
                {indexScanResult?.summary?.average_confluence_score != null && (
                  <span className="text-[11px] font-mono bg-[#1a253b] border border-[#314468] text-white px-2.5 py-0.5 rounded-full font-semibold shadow-sm">
                    Avg {indexScanResult.summary.average_confluence_score}
                  </span>
                )}
                {indexScanResult?.scanned_at && (
                  <span className="text-[11px] font-mono bg-[#121724] border border-[#1d2638] text-gray-400 px-2 py-0.5 rounded-full">
                    Last run: {indexScanResult.scanned_at} · {indexScanResult.run_mode || 'Manual'}
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={() => handleScanIndex(selectedIndex, true)}
                disabled={isScanningIndex}
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 transition-colors disabled:opacity-50 cursor-pointer shrink-0"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isScanningIndex ? 'animate-spin text-emerald-400' : ''}`} />
                <span>{isScanningIndex ? 'Scanning...' : 'Re-run Scan'}</span>
              </button>
            </div>

            <p className="mt-2 text-[11px] text-gray-400">
              Note: Table LTP may differ slightly from live price — click Re-run Scan or any stock for live data.
            </p>

            {isScanningIndex ? (
              <div className="py-12 flex flex-col items-center justify-center gap-3 text-emerald-400">
                <RefreshCw className="w-6 h-6 animate-spin" />
                <span className="text-xs font-mono">Running 5-Pillar Confluence Engine on {selectedIndex}...</span>
              </div>
            ) : (
              <ScannerTable
                stocks={filteredIndexRankings}
                selectedSymbol={isDeepDiveModalOpen ? selectedStock?.symbol : null}
                onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
                onBuyStock={(stock) => {
                  setOrderModalStock(stock);
                  setIsOrderModalOpen(true);
                }}
                emptyMessage={`No stocks matching "${searchQuery}" found in ${indexScanResult?.index_name || selectedIndex}.`}
                useWeeklyRank={false}
                isSandbox={demat?.mode === 'SANDBOX'}
                isMarketOpen={market?.is_market_open}
                watchlistSymbols={watchlistSymbols}
                onToggleWatchlist={handleToggleWatchlist}
              />
            )}
          </div>
        )}

        {/* 4. Recent NSE IPOs (Last 1 Year) */}
        {activeMainTab === 'RECENT_IPOS' && (
          <Suspense fallback={<div className="py-10 text-center text-xs text-gray-400 font-mono">Loading IPO tracker...</div>}>
            <RecentIposPanel
            ipoData={ipoData}
            ipoDays={ipoDays}
            isLoading={isLoadingIpos}
            liveIpos={liveIpos || { open: [], upcoming: [], source_available: true }}
            isLoadingLive={isLoadingLiveIpos}
            ipoSubTab={ipoSubTab}
            onChangeSubTab={setIpoSubTab}
            searchQuery={searchQuery}
            selectedSymbol={isDeepDiveModalOpen ? selectedStock?.symbol : null}
            isSandbox={demat?.mode === 'SANDBOX'}
            isMarketOpen={market?.is_market_open}
            watchlistSymbols={watchlistSymbols}
            onToggleWatchlist={handleToggleWatchlist}
            onChangeDays={(d) => {
              setIpoDays(d);
              fetchRecentIpos(d, false);
            }}
            onRefresh={() => fetchRecentIpos(ipoDays, true)}
            onRefreshLive={() => fetchLiveIpos(true)}
            onSelectStock={(sym) => fetchStockEvaluation(sym, true)}
            onBuyStock={(stock) => {
              setOrderModalStock(stock);
              setIsOrderModalOpen(true);
            }}
          />
          </Suspense>
        )}

        {/* 3. Open Positions & Demat Portfolio with SELL Actions */}
        {activeMainTab === 'PORTFOLIO_POSITIONS' && (
          <Suspense fallback={<div className="py-10 text-center text-xs text-gray-400 font-mono">Loading portfolio...</div>}>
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
          </Suspense>
        )}

        {/* 5. Personal Watchlist & Smart Telegram Alerts */}
        {activeMainTab === 'WATCHLIST' && (
          <div className="bg-[#0c101a] border border-[#1b2336] rounded-xl p-4 sm:p-5 shadow-xl space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[#1b2336]">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                  <Star className="w-4 h-4 text-amber-400 fill-amber-400" />
                  <span>Personal Watchlist &amp; Smart Telegram Alerts</span>
                </h2>
                <p className="text-xs text-gray-400 mt-0.5">
                  Star any stock across scans. Automatically dispatches a Telegram alert (24h cooldown) on VCP Pivot Breakout or Confluence ≥ 80.
                </p>
              </div>
              <button
                type="button"
                onClick={fetchWatchlist}
                disabled={isLoadingWatchlist}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-200 cursor-pointer self-start sm:self-center"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoadingWatchlist ? 'animate-spin text-emerald-400' : ''}`} />
                <span>Refresh</span>
              </button>
            </div>

            {!currentUser ? (
              <div className="py-10 text-center space-y-3">
                <p className="text-xs font-mono text-gray-400">Sign in to save your Personal Watchlist and receive Telegram alerts.</p>
                <button
                  type="button"
                  onClick={() => setIsAuthModalOpen(true)}
                  className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold cursor-pointer"
                >
                  Sign In to Enable Watchlist
                </button>
              </div>
            ) : watchlistItems.length === 0 ? (
              <div className="py-10 text-center text-xs font-mono text-gray-400">
                No starred stocks yet. Click the ⭐ icon on any stock row in Monday Top 15, Index Scanner, or IPO Tracker.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {watchlistItems.map((item) => (
                  <div
                    key={item.symbol}
                    onClick={() => fetchStockEvaluation(item.symbol, true)}
                    className="bg-[#0f1422] border border-[#1b2336] hover:border-emerald-500/40 rounded-xl p-3.5 flex items-center justify-between gap-3 cursor-pointer transition-colors"
                  >
                    <div>
                      <div className="font-mono font-bold text-sm text-white">{item.symbol}</div>
                      <div className="text-[11px] font-mono text-gray-400 mt-0.5">
                        {item.ltp ? `LTP ₹${Number(item.ltp).toLocaleString('en-IN')}` : 'Live tracking'} • Score ≥ {item.min_score}
                      </div>
                      <div className="flex items-center gap-1.5 mt-1.5 text-[10px] font-mono">
                        {item.alert_on_pivot && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/25">Pivot Alert</span>
                        )}
                        {item.alert_on_score && (
                          <span className="px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/25">Score Alert</span>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleToggleWatchlist(item.symbol);
                      }}
                      title="Remove from Watchlist"
                      className="p-2 rounded-lg bg-amber-500/15 border border-amber-500/35 text-amber-400 hover:bg-red-500/15 hover:text-red-400 hover:border-red-500/35 transition-colors cursor-pointer"
                    >
                      <Star className="w-4 h-4 fill-current" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </main>

      {/* Stock Deep-Dive Modal Drawer (Opens immediately with loader on click, closes on Esc or backdrop click) */}
      {isDeepDiveModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5 overflow-y-auto overscroll-contain"
          onClick={closeDeepDiveModal}
        >
          <div
            className="relative w-full max-w-5xl max-h-[92vh] overflow-y-auto rounded-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            {isLoadingStock && !selectedStock ? (
              <div className="bg-[#0c101a] border border-[#1d263a] rounded-2xl p-4 sm:p-6 shadow-2xl space-y-4 sm:space-y-5">
                <div className="flex items-center justify-between pb-4 border-b border-[#1b2336]">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400">
                      <Loader2 className="w-5 h-5 animate-spin" />
                    </div>
                    <div>
                      <h3 className="text-base sm:text-lg font-mono font-bold text-white">
                        {loadingStockSymbol || 'Loading Stock'}
                      </h3>
                      <p className="text-xs text-gray-400 font-mono">
                        Fetching live NSE quote, 5-Pillar Confluence &amp; AI thesis...
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={closeDeepDiveModal}
                    className="p-2 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white transition-colors cursor-pointer"
                    title="Close (Esc)"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                {/* Skeleton Trade Plan Strip */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {[0, 1, 2, 3].map((i) => (
                    <div key={i} className="h-16 rounded-xl bg-[#121724] border border-[#1e2638] animate-pulse" />
                  ))}
                </div>

                {/* Skeleton Chart Area */}
                <div className="h-56 sm:h-72 rounded-xl bg-[#090d16] border border-[#1b2336] flex flex-col items-center justify-center gap-2.5">
                  <Loader2 className="w-6 h-6 animate-spin text-blue-400" />
                  <span className="text-xs font-mono text-gray-400">
                    Preparing interactive candlestick chart...
                  </span>
                </div>

                {/* Skeleton Pillars */}
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                  {[0, 1, 2, 3, 4].map((i) => (
                    <div key={i} className="h-20 rounded-xl bg-[#121724] border border-[#1e2638] animate-pulse" />
                  ))}
                </div>
              </div>
            ) : !isLoadingStock && stockLoadError && !selectedStock ? (
              <div className="bg-[#0c101a] border border-[#1d263a] rounded-2xl p-4 sm:p-6 shadow-2xl max-w-lg mx-auto space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                      <AlertCircle className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="text-base font-bold text-white">
                        Unable to load {loadingStockSymbol || 'stock'}
                      </h3>
                      <p className="text-xs text-gray-400 mt-0.5">{stockLoadError}</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={closeDeepDiveModal}
                    className="p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white cursor-pointer"
                    title="Close (Esc)"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
                <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#1b2336]">
                  <button
                    type="button"
                    onClick={closeDeepDiveModal}
                    className="px-3.5 py-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] border border-[#232d42] text-xs font-medium text-gray-300 cursor-pointer"
                  >
                    Close
                  </button>
                  {loadingStockSymbol && (
                    <button
                      type="button"
                      onClick={() => fetchStockEvaluation(loadingStockSymbol, true)}
                      className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold cursor-pointer flex items-center gap-1.5"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                      <span>Retry</span>
                    </button>
                  )}
                </div>
              </div>
            ) : selectedStock ? (
              <div className="relative">
                {isLoadingStock && (
                  <div className="absolute inset-0 z-30 bg-[#080c14]/60 backdrop-blur-[2px] rounded-xl flex items-start justify-center pt-16 pointer-events-auto">
                    <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-[#0c101a] border border-blue-500/40 shadow-2xl text-xs font-mono text-white">
                      <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                      <span>Loading {loadingStockSymbol}...</span>
                    </div>
                  </div>
                )}
                {stockLoadError && !isLoadingStock && (
                  <div className="mb-2 px-3.5 py-2 rounded-xl bg-amber-500/15 border border-amber-500/35 text-amber-300 text-xs flex items-center justify-between gap-2">
                    <span>{stockLoadError}</span>
                    <button
                      type="button"
                      onClick={() => setStockLoadError(null)}
                      className="text-amber-400 hover:text-white font-bold cursor-pointer"
                    >
                      ✕
                    </button>
                  </div>
                )}
                <Suspense
                  fallback={
                    <div className="py-16 flex flex-col items-center justify-center gap-2.5 text-xs text-gray-400 font-mono bg-[#0c101a] rounded-xl border border-[#1d263a]">
                      <Loader2 className="w-6 h-6 animate-spin text-blue-400" />
                      <span>Loading chart &amp; thesis...</span>
                    </div>
                  }
                >
                  <StockConfluenceCard
                    stockData={selectedStock}
                    dematMode={demat?.mode}
                    isWatchlisted={watchlistSymbols.includes(selectedStock.symbol)}
                    onToggleWatchlist={handleToggleWatchlist}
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
                    onClose={closeDeepDiveModal}
                    onPrev={() => handleNavigateStock(-1)}
                    onNext={() => handleNavigateStock(1)}
                    hasPrev={currentIndex > 0}
                    hasNext={currentIndex !== -1 && currentIndex < currentList.length - 1}
                  />
                </Suspense>
              </div>
            ) : null}
          </div>
        </div>
      )}

      {/* Modals */}
      <Suspense
        fallback={
          isDematModalOpen ||
          isConnectBrokerOpen ||
          isNiftyChartOpen ||
          isOrderModalOpen ||
          isWhatsAppModalOpen ||
          isWhatsAppConfigOpen ||
          isAuthModalOpen ||
          isCommandOpen ? (
            <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
              <div className="inline-flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-[#0c101a] border border-[#20293d] shadow-2xl text-xs font-mono text-gray-200">
                <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                <span>Loading...</span>
              </div>
            </div>
          ) : null
        }
      >
      <DematPortfolioModal
        isOpen={isDematModalOpen}
        onClose={() => setIsDematModalOpen(false)}
        portfolio={demat}
        onExitPosition={handleExitPosition}
        onResetSandbox={handleResetSandbox}
        onOpenConnectBroker={() => {
          setIsDematModalOpen(false);
          setIsConnectBrokerOpen(true);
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
        isMarketOpen={market?.is_market_open}
        onViewDemat={() => {
          setSelectedStock(null);
          setActiveMainTab('PORTFOLIO_POSITIONS');
          fetchDemat();
          window.scrollTo({ top: 0, behavior: 'smooth' });
        }}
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
        indexKey={chartIndexKey}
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

      <CommandPalette
        isOpen={isCommandOpen}
        onClose={() => setIsCommandOpen(false)}
        mondayPicks={mondayData?.picks || []}
        onSelectStock={(sym) => {
          closeOverlayModals();
          fetchStockEvaluation(sym, true);
        }}
        onSelectIndex={(key) => {
          closeOverlayModals();
          closeDeepDiveModal();
          setSelectedIndex(key);
          handleScanIndex(key);
        }}
        onSelectTab={(tab) => {
          closeOverlayModals();
          closeDeepDiveModal();
          setActiveMainTab(tab);
          if (tab === 'INDEX_SCAN' && !indexScanResult) handleScanIndex(selectedIndex);
          if (tab === 'RECENT_IPOS') {
            if (!ipoData) fetchRecentIpos(ipoDays, false);
            if (!liveIpos) fetchLiveIpos(false);
          }
        }}
        onOpenNiftyChart={() => {
          closeOverlayModals();
          setChartIndexKey('NIFTY_50');
          setIsNiftyChartOpen(true);
        }}
        onOpenIndexChart={(key) => {
          closeOverlayModals();
          setChartIndexKey(key || 'NIFTY_50');
          setIsNiftyChartOpen(true);
        }}
        onOpenDemat={() => {
          closeOverlayModals();
          setIsDematModalOpen(true);
        }}
        onToggleBrief={() => {
          closeOverlayModals();
          closeDeepDiveModal();
          const next = !isBriefOpen;
          setIsBriefOpen(next);
          if (next && !marketBrief) fetchMarketBrief(false);
        }}
        onToggleTheme={toggleTheme}
        theme={theme}
      />
      </Suspense>

      {/* Interactive Terminal Status Footer */}
      <footer className="border-t border-[#1b2336] bg-[#0b0f19] mt-2 py-3 px-4 sm:px-6 text-[11px] text-gray-500 font-mono">
        <div className="max-w-[1850px] mx-auto flex flex-wrap items-center justify-between gap-2.5">
          {/* Left: Market Session Countdown + Active Demat Mode */}
          <div className="flex items-center gap-2.5 flex-wrap">
            <span className="inline-flex items-center gap-1.5 text-gray-400">
              <span className={`w-1.5 h-1.5 rounded-full ${market?.is_market_open ? 'bg-emerald-400 animate-pulse' : 'bg-gray-400'}`} />
              <span>
                {market?.is_market_open ? 'NSE Live · 09:15–15:30 IST' : `NSE Closed · ${nextOpenLabel}`}
              </span>
            </span>
            {demat && (
              <>
                <span className="text-gray-600">·</span>
                <button
                  type="button"
                  onClick={() => setIsDematModalOpen(true)}
                  className="text-gray-400 hover:text-white transition-colors cursor-pointer"
                  title="Open Demat Portfolio"
                >
                  {demat.mode === 'SANDBOX'
                    ? `Sandbox (₹${Math.round(demat.account_net_worth || demat.net_worth || 0).toLocaleString('en-IN')})`
                    : `Live (${demat.broker || 'Broker'})`}
                </button>
              </>
            )}
          </div>

          {/* Center: Interactive Command & Theme Shortcuts */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setIsCommandOpen(true)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#141a29] hover:bg-[#1e273d] border border-[#222b40] text-gray-300 hover:text-white transition-colors cursor-pointer text-[10px]"
              title="Open Command Palette (⌘K)"
            >
              <CommandIcon className="w-2.5 h-2.5 text-blue-400" />
              <span>K Command</span>
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#141a29] hover:bg-[#1e273d] border border-[#222b40] text-gray-300 hover:text-white transition-colors cursor-pointer text-[10px]"
              title={theme === 'light' ? 'Switch to Dark Terminal' : 'Switch to Navy + Mist Light'}
            >
              {theme === 'light' ? <Moon className="w-2.5 h-2.5 text-blue-400" /> : <Sun className="w-2.5 h-2.5 text-amber-400" />}
              <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
            </button>
          </div>

          {/* Right: Concise Analytical Disclaimer */}
          <span className="text-gray-500">
            5-Pillar Quant Engine · Analytical tool, not SEBI investment advice
          </span>
        </div>
      </footer>
    </div>
  );
}
