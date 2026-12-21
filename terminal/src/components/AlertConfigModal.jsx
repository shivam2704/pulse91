import React, { useState, useEffect, useRef } from 'react';
import { X, MessageSquare, Send, ExternalLink, Bell, Smartphone, CheckCircle2, RefreshCw, Unlink } from 'lucide-react';
import { api, authFetch } from '../services/api';

export default function AlertConfigModal({
  isOpen,
  onClose,
  currentPhone,
  onUpdatePhone
}) {
  const [activeChannel, setActiveChannel] = useState('TELEGRAM'); // 'TELEGRAM' | 'WHATSAPP'
  const [isTgLinked, setIsTgLinked] = useState(() => localStorage.getItem('pulse91_tg_linked') === 'true');
  const [tgUsername, setTgUsername] = useState(() => localStorage.getItem('pulse91_tg_username') || null);
  const [botUsername, setBotUsername] = useState(null);
  const [deepLink, setDeepLink] = useState(null);
  const [botConfigured, setBotConfigured] = useState(true);
  const [isWaitingLink, setIsWaitingLink] = useState(false);
  const [isLoadingConfig, setIsLoadingConfig] = useState(() => localStorage.getItem('pulse91_tg_linked') !== 'true');
  const pollRef = useRef(null);

  const [phoneNumber, setPhoneNumber] = useState(
    currentPhone ? currentPhone.replace(/^\+91/, '') : (localStorage.getItem('pulse91_whatsapp_phone')?.replace(/^\+91/, '') || '')
  );
  const [notifyBuySell, setNotifyBuySell] = useState(true);
  const [notifyTargets, setNotifyTargets] = useState(true);
  const [notifyMorning, setNotifyMorning] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [isTesting, setIsTesting] = useState(false);
  const [statusMessage, setStatusMessage] = useState(null);
  const [testPreview, setTestPreview] = useState(null);

  useEffect(() => {
    if (!isOpen) {
      if (pollRef.current) clearInterval(pollRef.current);
      setIsWaitingLink(false);
      return;
    }
    const hasCachedLink = localStorage.getItem('pulse91_tg_linked') === 'true';
    if (!hasCachedLink) setIsLoadingConfig(true);
    api.alerts.getConfig()
      .then((data) => {
        const linked = Boolean(data?.is_telegram_linked);
        const uname = data?.telegram_username || null;
        setIsTgLinked(linked);
        setTgUsername(uname);
        localStorage.setItem('pulse91_tg_linked', String(linked));
        if (uname) localStorage.setItem('pulse91_tg_username', uname);
        else localStorage.removeItem('pulse91_tg_username');
        setBotUsername(data?.telegram_bot_username || null);
        setDeepLink(data?.telegram_deep_link || null);
        setBotConfigured(data?.telegram_bot_configured !== false);
      })
      .catch(() => {})
      .finally(() => {
        setIsLoadingConfig(false);
      });

    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [isOpen]);

  if (!isOpen) return null;

  const checkTelegramConnection = async (silent = false) => {
    try {
      const data = await api.alerts.detectTelegram();
      if (data?.success && data?.linked) {
        if (pollRef.current) clearInterval(pollRef.current);
        setIsWaitingLink(false);
        setIsTgLinked(true);
        const uname = data.username || 'Telegram User';
        setTgUsername(uname);
        localStorage.setItem('pulse91_tg_linked', 'true');
        localStorage.setItem('pulse91_tg_username', uname);
        setStatusMessage({ type: 'success', text: `Connected to Telegram (@${data.username})!` });
        return true;
      }
      if (!silent) {
        setStatusMessage({ type: 'error', text: data?.error || 'Tap Start in Telegram first, then click Verify.' });
      }
    } catch (err) {
      if (!silent) setStatusMessage({ type: 'error', text: err.message || 'Verification failed.' });
    }
    return false;
  };

  const handleConnectTelegram = () => {
    if (!deepLink) {
      setStatusMessage({ type: 'error', text: 'Telegram bot is not configured on the server yet.' });
      return;
    }
    window.open(deepLink, '_blank', 'noopener,noreferrer');
    setIsWaitingLink(true);
    setStatusMessage({ type: 'success', text: 'Tap "Start" in Telegram — listening automatically for confirmation...' });

    if (pollRef.current) clearInterval(pollRef.current);
    let attempts = 0;
    pollRef.current = setInterval(async () => {
      attempts += 1;
      const ok = await checkTelegramConnection(true);
      if (ok || attempts >= 20) {
        clearInterval(pollRef.current);
        setIsWaitingLink(false);
      }
    }, 2000);
  };

  const handleDisconnectTelegram = async () => {
    setIsSaving(true);
    try {
      await api.alerts.disconnectTelegram();
      setIsTgLinked(false);
      setTgUsername(null);
      localStorage.setItem('pulse91_tg_linked', 'false');
      localStorage.removeItem('pulse91_tg_username');
      setTestPreview(null);
      setStatusMessage({ type: 'success', text: 'Telegram disconnected.' });
    } catch (err) {
      setStatusMessage({ type: 'error', text: err.message || 'Failed to disconnect.' });
    } finally {
      setIsSaving(false);
    }
  };

  const handleTestTelegram = async () => {
    setIsTesting(true);
    setStatusMessage(null);
    try {
      const data = await api.alerts.testTelegram();
      if (data?.success) {
        setStatusMessage({ type: 'success', text: 'Real alert sent to your Telegram!' });
        setTestPreview(data.preview);
      } else {
        setStatusMessage({ type: 'error', text: data?.error || 'Failed to send Telegram test alert.' });
      }
    } catch (err) {
      setStatusMessage({ type: 'error', text: err.message || 'Could not reach Telegram alert endpoint.' });
    } finally {
      setIsTesting(false);
    }
  };

  const cleanPhoneFull = phoneNumber.trim() ? (phoneNumber.trim().startsWith('+') ? phoneNumber.trim() : `+91${phoneNumber.trim()}`) : '';

  const handleSave = async (e) => {
    if (e) e.preventDefault();
    setIsSaving(true);
    setStatusMessage(null);
    try {
      if (!phoneNumber.trim()) {
        localStorage.removeItem('pulse91_whatsapp_phone');
        onUpdatePhone('');
        await authFetch('/api/v1/alerts/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ phone_number: '' })
        });
        setStatusMessage({ type: 'success', text: 'WhatsApp notifications disabled.' });
        setTimeout(() => onClose(), 800);
        return;
      }

      const res = await authFetch('/api/v1/alerts/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone_number: cleanPhoneFull })
      });
      const data = await res.json();
      if (data.success) {
        localStorage.setItem('pulse91_whatsapp_phone', cleanPhoneFull);
        onUpdatePhone(cleanPhoneFull);
        setStatusMessage({ type: 'success', text: `WhatsApp linked to ${cleanPhoneFull}!` });
        setTimeout(() => {
          onClose();
        }, 1000);
      } else {
        setStatusMessage({ type: 'error', text: data.detail || 'Failed to link WhatsApp.' });
      }
    } catch (err) {
      setStatusMessage({ type: 'error', text: 'Error connecting to backend alert router.' });
    } finally {
      setIsSaving(false);
    }
  };

  const handleSendTest = async () => {
    if (!phoneNumber.trim()) {
      setStatusMessage({ type: 'error', text: 'Enter a mobile number to receive a test alert.' });
      return;
    }

    setIsTesting(true);
    setStatusMessage(null);
    try {
      const res = await authFetch('/api/v1/alerts/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone_number: cleanPhoneFull })
      });
      const data = await res.json();
      if (data.success) {
        setStatusMessage({ type: 'success', text: `Test alert dispatched to ${cleanPhoneFull}!` });
        setTestPreview(data.preview);
      } else {
        setStatusMessage({ type: 'error', text: 'Failed to send test alert.' });
      }
    } catch (err) {
      setStatusMessage({ type: 'error', text: 'Could not reach alert engine.' });
    } finally {
      setIsTesting(false);
    }
  };

  const openWhatsAppDirect = () => {
    if (cleanPhoneFull) {
      const cleanNum = cleanPhoneFull.replace('+', '');
      window.open(`https://wa.me/${cleanNum}?text=Pulse91%20Terminal%20Connected%20Successfully!`, '_blank');
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overscroll-contain">
      <div className="bg-[#0c101a] border border-[#20293d] rounded-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto overscroll-contain shadow-2xl p-4 sm:p-6">
        {/* Header */}
        <div className="flex items-center justify-between pb-3.5 border-b border-[#1b2336]">
          <div className="flex items-center gap-2.5">
            <span className="p-2 rounded-xl bg-blue-500/15 text-blue-400 border border-blue-500/30">
              <MessageSquare className="w-5 h-5" />
            </span>
            <div>
              <h3 className="text-base font-bold text-white tracking-tight flex items-center gap-2">
                Trade Alert Gateway
                <span className="text-[10px] bg-blue-500/10 border border-blue-500/20 text-blue-400 px-2 py-0.5 rounded font-mono font-normal">
                  Telegram Live
                </span>
              </h3>
              <p className="text-xs text-gray-400 font-mono mt-0.5">
                Instant deal fills, Target 1 & Stop-Loss alerts
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Channel Switcher Tabs */}
        <div className="mt-4 grid grid-cols-2 gap-2 bg-[#121724] p-1 rounded-xl border border-[#1e2838]">
          <button
            type="button"
            onClick={() => { setActiveChannel('TELEGRAM'); setStatusMessage(null); }}
            className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeChannel === 'TELEGRAM'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/50'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <Send className="w-3.5 h-3.5 text-blue-400" />
            <span>Telegram</span>
            <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-blue-500/15 text-blue-400 border border-blue-500/30 font-mono">FREE LIVE</span>
          </button>
          <button
            type="button"
            onClick={() => { setActiveChannel('WHATSAPP'); setStatusMessage(null); }}
            className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeChannel === 'WHATSAPP'
                ? 'bg-amber-500/15 text-amber-300 border border-amber-500/40'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <MessageSquare className="w-3.5 h-3.5 text-amber-400" />
            <span>WhatsApp</span>
            <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 font-mono">COMING SOON</span>
          </button>
        </div>

        {/* Status Toast */}
        {statusMessage && (
          <div
            className={`mt-4 p-3 rounded-xl text-xs font-mono border flex items-center gap-2 ${
              statusMessage.type === 'success'
                ? 'bg-blue-500/15 border-blue-500/40 text-blue-300'
                : 'bg-red-500/15 border-red-500/40 text-red-300'
            }`}
          >
            <span className="w-2 h-2 rounded-full bg-current animate-pulse"></span>
            <span>{statusMessage.text}</span>
          </div>
        )}

        {activeChannel === 'TELEGRAM' ? (
          <div className="mt-4 space-y-4 text-xs">
            {isLoadingConfig ? (
              <div className="bg-[#121724] border border-[#1e2838] rounded-xl p-4 flex items-center gap-3 text-gray-400 font-mono text-xs">
                <RefreshCw className="w-4 h-4 animate-spin text-emerald-400 shrink-0" />
                <span>Checking Telegram connection...</span>
              </div>
            ) : isTgLinked ? (
              <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-white truncate">
                      Connected as {tgUsername ? `@${tgUsername}` : 'Telegram User'}
                    </div>
                    <div className="text-[11px] text-emerald-400 font-mono">
                      Instant Buy/Sell receipts & Target/SL alerts active
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleDisconnectTelegram}
                  disabled={isSaving}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#141a29] hover:bg-red-500/20 border border-[#27324a] hover:border-red-500/40 text-gray-300 hover:text-red-300 text-[11px] font-mono shrink-0 cursor-pointer"
                >
                  <Unlink className="w-3 h-3" />
                  <span>Disconnect</span>
                </button>
              </div>
            ) : (
              <div className="bg-[#121724] border border-[#1e2838] rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-gray-200 font-semibold flex items-center gap-1.5">
                    <Send className="w-4 h-4 text-emerald-400" />
                    1-Click Telegram Connect
                  </span>
                  {botUsername && (
                    <span className="text-[10px] font-mono text-gray-400">@{botUsername}</span>
                  )}
                </div>
                <p className="text-[11px] text-gray-400 leading-relaxed">
                  No phone number or Chat ID needed. Click below to open Telegram and tap <strong className="text-white">Start</strong> — Pulse91 links automatically.
                </p>

                {!botConfigured && (
                  <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200 font-mono text-[11px]">
                    Restart <code className="text-white">uvicorn</code> after adding <code className="text-white">TELEGRAM_BOT_TOKEN</code> to <code className="text-white">.env</code>.
                  </div>
                )}

                <div className="flex flex-col sm:flex-row items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={handleConnectTelegram}
                    disabled={!deepLink}
                    className="w-full sm:flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold transition-all shadow-lg disabled:opacity-40 cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    <span>{isWaitingLink ? 'Waiting for Start in Telegram...' : 'Connect Telegram'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => checkTelegramConnection(false)}
                    className="w-full sm:w-auto flex items-center justify-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-[#181f30] hover:bg-[#20293d] border border-[#27324a] text-gray-200 font-mono text-[11px] font-semibold transition-all cursor-pointer"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 text-emerald-400 ${isWaitingLink ? 'animate-spin' : ''}`} />
                    <span>Verify</span>
                  </button>
                </div>
              </div>
            )}

            {testPreview && (
              <div className="bg-[#090d16] border border-[#1a2336] rounded-xl p-3 font-mono text-[11px] text-gray-300 whitespace-pre-wrap leading-relaxed max-h-40 overflow-y-auto">
                <div className="text-[10px] text-emerald-400 font-bold uppercase pb-1 mb-1 border-b border-[#1b2336]">
                  Telegram Alert Sent
                </div>
                {testPreview}
              </div>
            )}

            {isTgLinked && (
              <div className="flex justify-end pt-3 border-t border-[#1b2336]">
                <button
                  type="button"
                  onClick={handleTestTelegram}
                  disabled={isTesting}
                  className="w-full sm:w-auto flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#161d2d] hover:bg-[#20293d] border border-[#27324a] text-gray-200 hover:text-white font-semibold transition-all disabled:opacity-40 cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5 text-emerald-400" />
                  <span>{isTesting ? 'Sending...' : '⚡ Send Real Test Alert'}</span>
                </button>
              </div>
            )}
          </div>
        ) : (
        <div className="mt-4 space-y-4 text-xs">
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-4 space-y-2.5 text-center">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/20 text-amber-300 font-mono text-[10px] font-bold uppercase">
              Coming Soon • Pro Tier
            </div>
            <h4 className="text-sm font-bold text-white">WhatsApp Cloud Alerts</h4>
            <p className="text-[11px] text-gray-300 leading-relaxed">
              Official Meta WhatsApp Business delivery is reserved for the upcoming Pro plan. Use <strong>Telegram</strong> right now for instant, 100% free trade alerts.
            </p>
            <button
              type="button"
              onClick={() => { setActiveChannel('TELEGRAM'); setStatusMessage(null); }}
              className="mt-1 inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold transition-all cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Use Telegram (Free Live)</span>
            </button>
          </div>
        </div>
        )}
      </div>
    </div>
  );
}
