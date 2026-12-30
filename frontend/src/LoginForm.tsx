import { useState, type FormEvent } from 'react';
import { ShieldCheck } from 'lucide-react';
import { login } from './api';
import type { User } from './types';

interface Props {
  onSuccess: (token: string, user: User) => void;
  sessionMessage?: string | null;
}

export function LoginForm({ onSuccess, sessionMessage }: Props) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const result = await login(email.trim(), password);
      onSuccess(result.access_token, result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="brand-mark">
          <div className="brand-icon">
            <ShieldCheck size={20} />
          </div>
          InvoiceGuard
        </div>
        <p className="auth-subtitle">
          AI-assisted 3-way invoice verification. Sign in with your clerk, manager, or admin account to review invoices.
        </p>

        {sessionMessage && !error && <div className="alert alert-info">{sessionMessage}</div>}
        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="manager@invoiceguard.local"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          <button className="btn btn-primary btn-full" type="submit" disabled={loading}>
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  );
}
