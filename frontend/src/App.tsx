import { useEffect, useState } from 'react';
import { LogOut, ShieldCheck } from 'lucide-react';
import { fetchMe, getStoredToken, setStoredToken, setUnauthorizedHandler } from './api';
import { AdminPanel } from './AdminPanel';
import { Dashboard } from './Dashboard';
import { InvoiceList } from './InvoiceList';
import { InvoiceReview } from './InvoiceReview';
import { LoginForm } from './LoginForm';
import type { User } from './types';
import { VendorsPage } from './VendorsPage';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [view, setView] = useState<'invoices' | 'dashboard' | 'vendors' | 'admin'>('invoices');

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      setSelectedId(null);
      setView('invoices');
      setSessionMessage('Your session expired. Please sign in again.');
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setChecking(false);
      return;
    }
    fetchMe()
      .then((me) => setUser(me))
      .catch(() => setStoredToken(null))
      .finally(() => setChecking(false));
  }, []);

  function handleLogin(token: string, loggedInUser: User) {
    setStoredToken(token);
    setSessionMessage(null);
    setUser(loggedInUser);
  }

  function handleLogout() {
    setStoredToken(null);
    setSessionMessage(null);
    setUser(null);
    setSelectedId(null);
  }

  if (checking) {
    return <div className="auth-page">Loading InvoiceGuard…</div>;
  }

  if (!user) {
    return <LoginForm onSuccess={handleLogin} sessionMessage={sessionMessage} />;
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div
            className="brand-mark"
            style={{ cursor: 'pointer' }}
            onClick={() => {
              setView('invoices');
              setSelectedId(null);
            }}
          >
            <div className="brand-icon" style={{ width: 30, height: 30 }}>
              <ShieldCheck size={17} />
            </div>
            InvoiceGuard
          </div>
          <nav style={{ display: 'flex', gap: 4 }}>
            <button
              className={`nav-pill ${view === 'invoices' ? 'active' : ''}`}
              onClick={() => {
                setView('invoices');
                setSelectedId(null);
              }}
            >
              Invoices
            </button>
            <button
              className={`nav-pill ${view === 'dashboard' ? 'active' : ''}`}
              onClick={() => {
                setView('dashboard');
                setSelectedId(null);
              }}
            >
              Dashboard
            </button>
            {(user.role === 'manager' || user.role === 'admin') && (
              <button
                className={`nav-pill ${view === 'vendors' ? 'active' : ''}`}
                onClick={() => {
                  setView('vendors');
                  setSelectedId(null);
                }}
              >
                Vendors &amp; Orders
              </button>
            )}
            {user.role === 'admin' && (
              <button
                className={`nav-pill ${view === 'admin' ? 'active' : ''}`}
                onClick={() => {
                  setView('admin');
                  setSelectedId(null);
                }}
              >
                Admin
              </button>
            )}
          </nav>
        </div>

        <div className="topbar-right">
          <div className="user-chip">
            <span>{user.email}</span>
            <span className="role-tag">{user.role}</span>
          </div>
          <button
            className="btn btn-secondary btn-sm"
            style={{ background: 'transparent', color: '#e2e8f0', borderColor: '#334155' }}
            onClick={handleLogout}
          >
            <LogOut size={14} /> Sign out
          </button>
        </div>
      </header>

      <main className="container">
        {view === 'dashboard' ? (
          <Dashboard />
        ) : view === 'vendors' && (user.role === 'manager' || user.role === 'admin') ? (
          <VendorsPage />
        ) : view === 'admin' && user.role === 'admin' ? (
          <AdminPanel currentUser={user} />
        ) : selectedId === null ? (
          <InvoiceList onSelect={setSelectedId} />
        ) : (
          <InvoiceReview invoiceId={selectedId} user={user} onBack={() => setSelectedId(null)} />
        )}
      </main>
    </div>
  );
}
