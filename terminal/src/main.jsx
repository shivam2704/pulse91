import React, { useEffect, useState } from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import { getSession, onAuthStateChange, touchActivity } from './services/supabaseAuth.js';
import './index.css';

function OAuthPopupCallback() {
  const [status, setStatus] = useState('Completing Google sign-in...');
  const [canCloseManually, setCanCloseManually] = useState(false);

  useEffect(() => {
    let finished = false;
    let fallbackTimer = null;

    const finish = () => {
      if (finished) return;
      finished = true;
      if (fallbackTimer) clearTimeout(fallbackTimer);
      touchActivity();
      try {
        if (window.opener && !window.opener.closed) {
          window.opener.postMessage({ type: 'PULSE91_OAUTH_COMPLETE' }, window.location.origin);
        }
      } catch {}
      setStatus('Signed in! Closing window...');
      setTimeout(() => {
        try {
          window.close();
        } catch {}
        // If browser blocked programmatic close, offer a manual button
        setCanCloseManually(true);
      }, 150);
    };

    const hasCodeOrToken =
      window.location.search.includes('code=') ||
      window.location.hash.includes('access_token=');

    const hasError =
      window.location.search.includes('error=') ||
      window.location.hash.includes('error=');

    if (hasError) {
      setStatus('Sign-in was cancelled or failed.');
      finish();
      return undefined;
    }

    const authSub = onAuthStateChange((event, session) => {
      if (session && (event === 'SIGNED_IN' || event === 'INITIAL_SESSION' || event === 'TOKEN_REFRESHED')) {
        finish();
      }
    });

    // Trigger Supabase URL code/session exchange immediately
    getSession()
      .then((session) => {
        if (session) {
          finish();
        } else if (!hasCodeOrToken) {
          finish();
        }
      })
      .catch(() => {
        finish();
      });

    // Safety timeout so popup never hangs indefinitely
    fallbackTimer = setTimeout(() => {
      finish();
    }, 5000);

    return () => {
      if (fallbackTimer) clearTimeout(fallbackTimer);
      authSub?.data?.subscription?.unsubscribe();
    };
  }, []);

  return (
    <div
      style={{
        backgroundColor: 'var(--surface-canvas)',
        color: 'var(--text-primary)',
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '24px',
        fontFamily: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif"
      }}
    >
      <div
        style={{
          backgroundColor: 'var(--surface-card)',
          border: '1px solid var(--border-subtle)',
          borderRadius: '16px',
          padding: '28px 24px',
          maxWidth: '340px',
          width: '100%',
          textAlign: 'center',
          boxShadow: '0 8px 30px rgba(0, 0, 0, 0.16)'
        }}
      >
        <div
          style={{
            width: '40px',
            height: '40px',
            margin: '0 auto 14px',
            borderRadius: '10px',
            backgroundColor: '#0F1B2D',
            border: '1px solid rgba(16, 185, 129, 0.45)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center'
          }}
        >
          <svg width="22" height="22" viewBox="0 0 64 64" fill="none" aria-hidden="true">
            <path d="M8 38H18L24 23L31 46L39 17L45 32H56" stroke="#34d399" strokeWidth="5.5" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="56" cy="32" r="4" fill="#10b981" />
          </svg>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', marginBottom: '6px' }}>
          {!canCloseManually && (
            <span
              aria-hidden="true"
              style={{
                width: '14px',
                height: '14px',
                border: '2px solid rgba(59, 130, 246, 0.25)',
                borderTopColor: '#3B82F6',
                borderRadius: '9999px',
                display: 'inline-block',
                animation: 'p91-spin 0.7s linear infinite'
              }}
            />
          )}
          <span style={{ fontSize: '14px', fontWeight: 700 }}>{status}</span>
        </div>

        <p style={{ fontSize: '12px', color: 'var(--text-muted)', margin: 0 }}>
          {canCloseManually ? 'You can safely close this popup and return to Pulse91.' : 'Returning you to Pulse91 Terminal...'}
        </p>

        {canCloseManually && (
          <button
            type="button"
            onClick={() => window.close()}
            style={{
              marginTop: '14px',
              padding: '8px 16px',
              borderRadius: '8px',
              border: 'none',
              backgroundColor: '#2563EB',
              color: '#ffffff',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer'
            }}
          >
            Close Window
          </button>
        )}

        <style>{`@keyframes p91-spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    </div>
  );
}

const isOAuthPopup =
  typeof window !== 'undefined' &&
  window.location.search.includes('oauth_popup=1') &&
  (Boolean(window.opener) || window.name === 'pulse91_google_oauth');

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('Pulse91 UI Error caught by boundary:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{ backgroundColor: '#080b11', color: '#f87171', minHeight: '100vh', padding: '40px', fontFamily: 'monospace' }}>
          <h2 style={{ fontSize: '20px', color: '#ef4444' }}>Pulse91 Terminal Encountered an Error</h2>
          <p style={{ color: '#94a3b8', marginTop: '10px' }}>{this.state.error?.message || 'Unknown render error'}</p>
          <button
            onClick={() => window.location.reload()}
            style={{ marginTop: '20px', padding: '8px 16px', background: '#10b981', color: 'white', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: 'bold' }}
          >
            Reload Terminal
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      {isOAuthPopup ? <OAuthPopupCallback /> : <App />}
    </ErrorBoundary>
  </React.StrictMode>
);
