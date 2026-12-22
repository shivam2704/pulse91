import React, { useState, useEffect } from 'react';
import { X, ShieldCheck, Key, Lock, ArrowRight, ExternalLink, CheckCircle, AlertCircle, User, Smartphone, Eye, EyeOff } from 'lucide-react';
import { api } from '../services/api';

const BROKERS_CONFIG = {
  Groww: {
    id: 'Groww',
    name: 'Groww Trade API',
    tagline: 'Official growwapi SDK (API Key + Secret or TOTP Auto-Rotation)',
    portalUrl: 'https://groww.in/trade-api',
    helpGuide: 'Go to groww.in/trade-api -> Generate API Key & Secret (daily approval) OR TOTP API Key + TOTP Secret (auto-rotates daily).',
    fields: [
      { key: 'apiKey', label: 'Groww API Key (JWT Header)', placeholder: 'Paste eyJraWQiOi... token', type: 'password', icon: Key },
      { key: 'apiSecret', label: 'Groww API Secret (Optional if TOTP Secret given)', placeholder: 'Paste 32-char Secret Key', type: 'password', icon: Lock, optional: true },
      { key: 'totp', label: 'Groww TOTP Secret (Optional — Auto-Daily Rotation)', placeholder: 'Base32 TOTP secret for zero-relogin rotation', type: 'password', icon: Smartphone, optional: true }
    ]
  },
  DhanHQ: {
    id: 'DhanHQ',
    name: 'DhanHQ API v2',
    tagline: 'Official dhanhq SDK (Client ID + Permanent Access Token)',
    portalUrl: 'https://dhanhq.co',
    helpGuide: 'Dhan Mobile/Web -> Profile -> Access DhanHQ API -> Generate Access Token.',
    fields: [
      { key: 'clientId', label: 'Dhan Client ID', placeholder: 'e.g. 1000123456', type: 'text', icon: User },
      { key: 'accessToken', label: 'Dhan Access Token (JWT)', placeholder: 'Paste generated DhanHQ Access Token...', type: 'password', icon: Key }
    ]
  },
  Zerodha: {
    id: 'Zerodha',
    name: 'Zerodha Kite Connect',
    tagline: 'Official kiteconnect v3 (API Key + Access / Request Token)',
    portalUrl: 'https://kite.trade',
    helpGuide: 'kite.trade -> Create App -> Copy API Key, Secret and morning Access Token.',
    fields: [
      { key: 'apiKey', label: 'Kite API Key', placeholder: 'e.g. 2s8f09d8f...', type: 'password', icon: Key },
      { key: 'accessToken', label: 'Kite Access Token (or Daily Request Token)', placeholder: 'Paste daily access_token...', type: 'password', icon: Lock },
      { key: 'apiSecret', label: 'Kite API Secret (Optional if token provided)', placeholder: 'Paste API Secret...', type: 'password', icon: Lock }
    ]
  },
  AngelOne: {
    id: 'AngelOne',
    name: 'Angel One SmartAPI',
    tagline: 'Official smartapi-python (Client ID + MPIN + TOTP)',
    portalUrl: 'https://smartapi.angelone.in',
    helpGuide: 'smartapi.angelone.in -> My Apps (API Key) & Enable TOTP (Base32 Secret) -> enter Angel Client ID & 4-digit MPIN.',
    fields: [
      { key: 'apiKey', label: 'SmartAPI Key', placeholder: 'Paste SmartAPI App Key...', type: 'password', icon: Key },
      { key: 'clientId', label: 'Angel Client ID (from Profile)', placeholder: 'e.g. S123456', type: 'text', icon: User },
      { key: 'pin', label: 'Angel Trading MPIN', placeholder: '4-digit Angel One MPIN', type: 'password', icon: Lock },
      { key: 'totp', label: 'TOTP Base32 Secret or 6-Digit Code', placeholder: 'Paste Base32 Secret from Enable TOTP', type: 'password', icon: Smartphone }
    ]
  }
};

const normalizeBrokerKey = (name) => {
  const s = (name || '').toLowerCase();
  if (s.includes('angel')) return 'AngelOne';
  if (s.includes('dhan')) return 'DhanHQ';
  if (s.includes('zerodha') || s.includes('kite')) return 'Zerodha';
  if (s.includes('groww')) return 'Groww';
  return null;
};

export default function ConnectBrokerModal({
  isOpen,
  onClose,
  activeBroker,
  activeMode,
  onConnected,
  onDisconnect,
  currentUser,
  onOpenAuthModal
}) {
  const activeBrokerKey = normalizeBrokerKey(activeBroker);
  const [selectedBroker, setSelectedBroker] = useState(activeBrokerKey || 'Groww');
  const [formData, setFormData] = useState({
    apiKey: '',
    apiSecret: '',
    clientId: '',
    accessToken: '',
    pin: '',
    totp: ''
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [statusMessage, setStatusMessage] = useState(null);
  const [revealedFields, setRevealedFields] = useState({});
  const [fieldErrors, setFieldErrors] = useState({});
  const [showUpdateForm, setShowUpdateForm] = useState(false);

  const isConnectedSelected = activeMode === 'LIVE_DEMAT' && activeBrokerKey === selectedBroker;

  useEffect(() => {
    if (isOpen && activeBrokerKey) {
      setSelectedBroker(activeBrokerKey);
      setStatusMessage(null);
      setFieldErrors({});
      setShowUpdateForm(false);
    }
  }, [isOpen, activeBrokerKey]);

  if (!isOpen) return null;

  const currentBroker = BROKERS_CONFIG[selectedBroker] || BROKERS_CONFIG.Groww;

  const handleInputChange = (fieldKey, value) => {
    setFormData((prev) => ({ ...prev, [fieldKey]: value }));
    if (fieldErrors[fieldKey]) {
      setFieldErrors((prev) => ({ ...prev, [fieldKey]: false }));
    }
  };

  const handleConnect = async (e) => {
    e.preventDefault();
    const missing = currentBroker.fields.filter((f) => !f.optional && !(formData[f.key] || '').trim());
    if (missing.length > 0) {
      const errs = {};
      missing.forEach((f) => { errs[f.key] = true; });
      setFieldErrors(errs);
      setStatusMessage({ type: 'error', text: `Please fill required field(s): ${missing.map((f) => f.label).join(', ')}` });
      return;
    }
    setFieldErrors({});
    setIsSubmitting(true);
    setStatusMessage(null);

    const payload = {
      broker: selectedBroker,
      api_key: (formData.apiKey || formData.clientId || '').trim(),
      api_secret: (formData.apiSecret || formData.accessToken || '').trim(),
      client_id: (formData.clientId || '').trim(),
      access_token: (formData.accessToken || '').trim(),
      pin: (formData.pin || '').trim(),
      totp_secret: (formData.totp || '').trim()
    };

    try {
      const data = await api.demat.connectBroker(payload);
      if (data.success) {
        setStatusMessage({ type: 'success', text: `${data.message} Syncing live Demat portfolio...` });
        await onConnected(selectedBroker);
        onClose();
      } else {
        setStatusMessage({ type: 'error', text: data.detail || 'Authentication failed. Check your API credentials.' });
      }
    } catch (err) {
      setStatusMessage({ type: 'error', text: err.message || 'Authentication error' });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDisconnect = async () => {
    setIsSubmitting(true);
    try {
      await api.demat.disconnectBroker();
      setStatusMessage({ type: 'success', text: 'Disconnected broker. Returning to Sandbox...' });
      await onDisconnect();
      onClose();
    } catch (e) {
      console.warn(e);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overscroll-contain">
      <div className="bg-[#0c101a] border border-[#1e2638] rounded-2xl w-full max-w-lg max-h-[92vh] overflow-y-auto overscroll-contain shadow-2xl p-4 sm:p-6">
        {/* Header */}
        <div className="flex items-center justify-between pb-3.5 border-b border-[#1b2336]">
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <ShieldCheck className="w-4 h-4" />
            </span>
            <div>
              <h3 className="text-base font-bold text-white">Direct Demat Connection</h3>
              <p className="text-xs text-gray-400">Authentic SEBI broker SDK integrations</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-[#161d2d] hover:bg-[#20293d] text-gray-400 hover:text-white"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Guest Lock Guard: Explain Sandbox vs Live Broker before asking for Sign In */}
        {!currentUser ? (
          <div className="mt-5 p-6 bg-[#121826] border border-amber-500/30 rounded-xl text-center">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 border border-amber-500/30 text-amber-400 text-[11px] font-semibold mb-3">
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Sandbox Paper Mode Active</span>
            </div>
            <h4 className="text-sm font-bold text-white mb-2">Connect a Live SEBI Broker</h4>
            <p className="text-xs text-gray-400 mb-5 max-w-sm mx-auto leading-relaxed">
              You&apos;re currently trading safely in <strong className="text-gray-200">Sandbox mode</strong> with virtual capital. Sign in to encrypt your broker keys and connect Groww, Zerodha, DhanHQ, or Angel One for live execution.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onOpenAuthModal?.();
                }}
                className="w-full sm:w-auto bg-emerald-500 hover:bg-emerald-400 text-black font-bold text-xs px-5 py-2.5 rounded-lg transition-colors flex items-center justify-center gap-1.5 shadow-lg cursor-pointer"
              >
                <User className="w-4 h-4" />
                <span>Sign In to Connect Broker</span>
              </button>
              <button
                type="button"
                onClick={onClose}
                className="w-full sm:w-auto bg-[#1a2336] hover:bg-[#222f47] text-gray-300 text-xs px-4 py-2.5 rounded-lg transition-colors cursor-pointer"
              >
                Continue in Sandbox
              </button>
            </div>
          </div>
        ) : (
          /* Form for authenticated users */
          <>
            {/* Broker Selector Tabs */}
            <div className="mt-4">
              <label className="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-2">
                Select Live Demat Broker:
              </label>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {Object.keys(BROKERS_CONFIG).map((key) => {
                  const b = BROKERS_CONFIG[key];
                  const isSelected = selectedBroker === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => {
                        setSelectedBroker(key);
                        setStatusMessage(null);
                      }}
                      className={`py-2 px-2.5 rounded-lg text-xs font-semibold border transition-all text-center ${
                        isSelected
                          ? 'bg-blue-500/15 border-blue-500 text-blue-300'
                          : 'bg-[#121724] border-[#1e2638] text-gray-400 hover:text-gray-200 hover:bg-[#161e30]'
                      }`}
                    >
                      {b.name.split(' ')[0]}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Active Connection Summary (hides empty inputs unless user clicks Update Credentials) */}
            {isConnectedSelected && !showUpdateForm ? (
              <div className="mt-4 space-y-3">
                <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-lg p-3.5 text-xs flex items-start gap-2.5 text-emerald-300">
                  <CheckCircle className="w-4 h-4 shrink-0 mt-0.5 text-emerald-400" />
                  <div>
                    <p className="font-semibold">Connected to {currentBroker.name}</p>
                    <p className="text-[11px] text-emerald-300/80 mt-1 leading-relaxed">
                      Your credentials are encrypted with Fernet in the server vault and never sent back to the browser.
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 pt-1">
                  <button
                    type="button"
                    disabled={isSubmitting}
                    onClick={handleDisconnect}
                    className="px-3.5 py-2 bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 rounded-lg text-xs font-semibold transition-colors cursor-pointer"
                  >
                    Disconnect
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowUpdateForm(true)}
                    className="px-3.5 py-2 bg-[#161e30] hover:bg-[#1e2940] text-gray-200 border border-[#24304a] rounded-lg text-xs font-semibold transition-colors cursor-pointer"
                  >
                    Update Credentials
                  </button>
                </div>
              </div>
            ) : (
            <>
            {/* Broker Meta & Official Docs Link */}
            <div className="mt-3.5 bg-[#101625] border border-[#1b2538] rounded-lg p-3 text-xs">
              <div className="flex items-center justify-between text-gray-200 font-semibold mb-1">
                <span>{currentBroker.name}</span>
                <div className="flex items-center gap-3">
                  {isConnectedSelected && (
                    <button
                      type="button"
                      onClick={() => setShowUpdateForm(false)}
                      className="text-[11px] text-gray-400 hover:text-white cursor-pointer"
                    >
                      Cancel
                    </button>
                  )}
                  <a
                    href={currentBroker.portalUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 text-[11px] text-blue-400 hover:underline"
                  >
                    <span>API Portal</span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              </div>
              <p className="text-[11px] text-gray-400 leading-relaxed">
                {currentBroker.helpGuide}
              </p>
            </div>

            {/* Connect Form */}
            <form onSubmit={handleConnect} className="mt-4 space-y-3">
              {currentBroker.fields.map((field) => {
                const IconComponent = field.icon;
                return (
                  <div key={field.key}>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-gray-300">
                        {field.label}
                        {!field.optional && (
                          <span className="text-rose-400 ml-1" title="Mandatory">*</span>
                        )}
                      </label>
                      {field.optional && (
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded text-gray-400 bg-[#141b2c]">
                          Optional
                        </span>
                      )}
                    </div>
                    <div className="relative flex items-center">
                      <div className="absolute left-3 text-gray-500 pointer-events-none">
                        <IconComponent className="w-4 h-4" />
                      </div>
                      <input
                        type={field.type === 'password' && revealedFields[field.key] ? 'text' : field.type}
                        value={formData[field.key] || ''}
                        onChange={(e) => handleInputChange(field.key, e.target.value)}
                        placeholder={field.placeholder}
                        required={!field.optional}
                        autoComplete="off"
                        className={`w-full bg-[#121724] border ${fieldErrors[field.key] ? 'border-rose-500/80' : 'border-[#1e2638]'} rounded-lg pl-9 ${field.type === 'password' ? 'pr-9' : 'pr-3'} py-2 text-xs text-white placeholder-gray-600 focus:outline-none focus:border-blue-500/80 font-mono transition-colors`}
                      />
                      {field.type === 'password' && (
                        <button
                          type="button"
                          onClick={() => setRevealedFields((prev) => ({ ...prev, [field.key]: !prev[field.key] }))}
                          aria-label={revealedFields[field.key] ? `Hide ${field.label}` : `Show ${field.label}`}
                          className="absolute right-2.5 text-gray-500 hover:text-gray-300 cursor-pointer"
                        >
                          {revealedFields[field.key] ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}

              {statusMessage && (
                <div
                  className={`p-3 rounded-lg text-xs flex items-center gap-2 ${
                    statusMessage.type === 'success'
                      ? 'bg-emerald-500/10 border border-emerald-500/30 text-emerald-300'
                      : 'bg-red-500/10 border border-red-500/30 text-red-300'
                  }`}
                >
                  {statusMessage.type === 'success' ? (
                    <CheckCircle className="w-4 h-4 shrink-0 text-emerald-400" />
                  ) : (
                    <AlertCircle className="w-4 h-4 shrink-0 text-red-400" />
                  )}
                  <span>{statusMessage.text}</span>
                </div>
              )}

              <div className="pt-2 flex items-center justify-between gap-3">
                {activeMode === 'LIVE_DEMAT' && (
                  <button
                    type="button"
                    disabled={isSubmitting}
                    onClick={handleDisconnect}
                    className="px-3 py-2 bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 rounded-lg text-xs font-semibold transition-colors"
                  >
                    Disconnect
                  </button>
                )}

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="flex-1 bg-emerald-500 hover:bg-emerald-400 text-black font-bold text-xs py-2 px-4 rounded-lg flex items-center justify-center gap-1.5 transition-colors disabled:opacity-50 ml-auto"
                >
                  <span>{isSubmitting ? 'Authenticating...' : `Connect ${selectedBroker} Account`}</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </form>
            </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
