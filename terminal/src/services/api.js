/**
 * pulse91/terminal/src/services/api.js
 * Centralized Typed API Client for Pulse91 Dalal Street Quant Terminal.
 * Supports Supabase JWT Auth and 2-Hour Auto-Expiring Cookie Guest Isolation.
 */

import { getAccessToken } from './supabaseAuth';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');

export function apiUrl(path) {
  return `${API_BASE_URL}${path}`;
}

export function getWsUrl() {
  if (API_BASE_URL) {
    return `${API_BASE_URL.replace(/^http/, 'ws')}/ws`;
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = window.location.hostname === 'localhost' ? 'localhost:8000' : window.location.host;
  return `${protocol}//${host}/ws`;
}

function getCookie(name) {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'));
  return match ? decodeURIComponent(match[2]) : null;
}

function setCookie(name, value, maxAgeSeconds = 1800) { // 30 Min TTL
  if (typeof document === 'undefined') return;
  document.cookie = `${name}=${encodeURIComponent(value)}; max-age=${maxAgeSeconds}; path=/; SameSite=Lax`;
}

export function getOrCreateGuestId() {
  let gid = getCookie('pulse91_guest_id');
  if (!gid) {
    gid = 'GUEST_' + Math.random().toString(36).substring(2, 10).toUpperCase();
    setCookie('pulse91_guest_id', gid, 1800); // 30 minutes auto-expire
  }
  return gid;
}

export async function authFetch(endpoint, options = {}) {
  const url = apiUrl(endpoint);
  const token = await getAccessToken().catch(() => null);
  const guestId = getOrCreateGuestId();

  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { 'Authorization': `Bearer ${token}` } : { 'X-Guest-ID': guestId }),
    ...(options.headers || {})
  };

  return fetch(url, { credentials: 'include', ...options, headers });
}

async function request(endpoint, options = {}) {
  const response = await authFetch(endpoint, options);
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(errorData.detail || `HTTP Error ${response.status}: ${response.statusText}`);
  }
  return response.json();
}

export const api = {
  // Scanner & Quant Analytics
  scan: {
    getIndices: () => request('/api/v1/scan/indices'),
    getRegime: () => request('/api/v1/scan/regime'),
    getMondayTop15: (refresh = false) => request(`/api/v1/scan/monday-top15${refresh ? '?refresh=true' : ''}`),
    getMondayTrackRecord: (weeks = 8) => request(`/api/v1/scan/monday-track-record?weeks=${weeks}`),
    getRecentIpos: (days = 365, limit = 100, refresh = false) => {
      const params = new URLSearchParams({ days: String(days), limit: String(limit) });
      if (refresh) params.append('refresh', 'true');
      return request(`/api/v1/scan/ipos?${params.toString()}`);
    },
    getOpenUpcomingIpos: (refresh = false) => request(`/api/v1/scan/ipos/live${refresh ? '?refresh=true' : ''}`),
    analyzeOpenIpo: (payload) => request('/api/v1/scan/ipos/analyze', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
    scanIndex: (indexKey, limit = null, refresh = false) => {
      const params = new URLSearchParams();
      params.append('index_key', indexKey);
      if (limit) params.append('limit', limit);
      if (refresh) params.append('force_refresh', 'true');
      return request(`/api/v1/scan/index?${params.toString()}`);
    },
    getStockDeepDive: (symbol) => request(`/api/v1/scan/stock/${symbol}`),
    getShareholding: (symbol) => request(`/api/v1/scan/shareholding/${symbol}`),
    getCorporateEvents: (symbol) => request(`/api/v1/scan/events/${symbol}`),
    explainStock: (symbol, refresh = false) => request(`/api/v1/scan/explain/${symbol}${refresh ? '?refresh=true' : ''}`),
    getMarketBrief: (refresh = false) => request(`/api/v1/scan/market-brief${refresh ? '?refresh=true' : ''}`),
    getCandles: (symbol, timeframe = 'D', count = null) => {
      const q = count ? `&count=${count}` : '';
      return request(`/api/v1/scan/candles/${symbol}?timeframe=${timeframe}${q}`);
    }
  },

  // Demat & Portfolio Ledger
  demat: {
    getOverview: () => request('/api/v1/demat/overview'),
    getDepth: (symbol, refresh = false) =>
      request(`/api/v1/demat/depth/${encodeURIComponent(symbol)}${refresh ? '?refresh=true' : ''}`),
    resetSandbox: (capital = 10000.0) => request('/api/v1/demat/reset', {
      method: 'POST',
      body: JSON.stringify({ amount: capital })
    }),
    switchMode: (payload) => request('/api/v1/demat/mode', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
    connectBroker: (payload) => request('/api/v1/demat/connect', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
    disconnectBroker: () => request('/api/v1/demat/disconnect', {
      method: 'POST'
    })
  },

  // Trade Execution & Risk
  trade: {
    placeOrder: (orderPayload) => request('/api/v1/trade/order', {
      method: 'POST',
      body: JSON.stringify(orderPayload)
    }),
    exitPosition: (symbol) => request('/api/v1/trade/exit', {
      method: 'POST',
      body: JSON.stringify({ symbol })
    }),
    getHistory: () => request('/api/v1/trade/history'),
    getAnalytics: (mode = null) => request(`/api/v1/trade/analytics${mode ? `?mode=${encodeURIComponent(mode)}` : ''}`),
    getAutotraderStatus: () => request('/api/v1/trade/autotrader/status'),
    toggleAutotrader: (isActive) => request('/api/v1/trade/autotrader/toggle', {
      method: 'POST',
      body: JSON.stringify({ is_active: isActive })
    }),
    updateAutotraderConfig: (config) => request('/api/v1/trade/autotrader/config', {
      method: 'POST',
      body: JSON.stringify(config)
    }),
    runAutotraderCycle: () => request('/api/v1/trade/autotrader/cycle', {
      method: 'POST'
    }),
    resetKillSwitch: () => request('/api/v1/trade/kill-switch/reset', {
      method: 'POST'
    })
  },

  // Alerts & Notifications
  alerts: {
    getConfig: () => request('/api/v1/alerts/config'),
    detectTelegram: () => request('/api/v1/alerts/telegram/detect', {
      method: 'POST'
    }),
    testTelegram: () => request('/api/v1/alerts/telegram/test', {
      method: 'POST',
      body: JSON.stringify({})
    }),
    disconnectTelegram: () => request('/api/v1/alerts/telegram/disconnect', {
      method: 'POST'
    }),
    getLogs: () => request('/api/v1/alerts/logs'),
    formatWhatsApp: (symbol) => request(`/api/v1/alerts/whatsapp/format?symbol=${symbol}`, {
      method: 'POST'
    }),
    sendWhatsApp: (symbol, phone) => request('/api/v1/alerts/whatsapp/send', {
      method: 'POST',
      body: JSON.stringify({ symbol, phone_number: phone })
    }),
    updateWhatsAppConfig: (config) => request('/api/v1/alerts/whatsapp/config', {
      method: 'POST',
      body: JSON.stringify(config)
    })
  },

  // Personal Watchlist & Smart Alerts
  watchlist: {
    getAll: () => request('/api/v1/watchlist'),
    add: (payload) => request('/api/v1/watchlist', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
    remove: (symbol) => request(`/api/v1/watchlist/${encodeURIComponent(symbol)}`, {
      method: 'DELETE'
    })
  }
};
