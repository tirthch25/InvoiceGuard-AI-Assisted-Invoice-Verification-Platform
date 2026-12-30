import { useEffect, useState } from 'react';
import { LogOut, ShieldCheck } from 'lucide-react';
import { fetchMe, getStoredToken, setStoredToken } from './api';
import { InvoiceList } from './InvoiceList';
import { InvoiceReview } from './InvoiceReview';
import { LoginForm } from './LoginForm';
import type { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [selectedId, setSelectedId] = useState<number | null>(null);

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
    setUser(loggedInUser);
  }

  function handleLogout() {
    setStoredToken(null);
    setUser(null);
    setSelectedId(null);
  }

  if (checking) {
    return <div className="auth-page">Loading InvoiceGuard…</div>;
  }

  if (!user) {
    return <LoginForm onSuccess={handleLogin} />;
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand-mark" style={{ cursor: 'pointer' }} onClick={() => setSelectedId(null)}>
            <div className="brand-icon" style={{ width: 30, height: 30 }}>
              <ShieldCheck size={17} />
            </div>
            InvoiceGuard
          </div>
          <nav style={{ display: 'flex', gap: 4 }}>
            <button
              className={`nav-pill ${selectedId === null ? 'active' : ''}`}
              onClick={() => setSelectedId(null)}
            >
              Invoices
            </button>
            <button className="nav-pill" disabled title="Coming in Phase 7">
              Dashboard
            </button>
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
        {selectedId === null ? (
          <InvoiceList onSelect={setSelectedId} />
        ) : (
          <InvoiceReview invoiceId={selectedId} user={user} onBack={() => setSelectedId(null)} />
        )}
      </main>
    </div>
  );
}
