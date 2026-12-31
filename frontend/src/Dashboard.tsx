import { useEffect, useState } from 'react';
import { AlertTriangle, Building2, DollarSign, FileCheck2, RefreshCw, ShieldAlert } from 'lucide-react';
import { fetchDashboardSummary } from './api';
import { StatusBadge } from './StatusBadge';
import type { DashboardSummary, InvoiceStatus } from './types';

const STATUS_ORDER: InvoiceStatus[] = [
  'needs_review',
  'on_hold',
  'approved',
  'rejected',
  'uploaded',
  'processing',
  'failed',
];

function fmtUsd(amount: string): string {
  const num = Number(amount);
  if (Number.isNaN(num)) return amount;
  return `$${num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchDashboardSummary());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const maxRuleRisk = Math.max(
    1,
    ...(data?.by_rule.map((r) => Math.max(0, Number(r.amount_at_risk))) ?? [1]),
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Dashboard</h1>
          <p className="page-subtitle">
            Live database totals — open money at risk is deduplicated per invoice and excludes approved and rejected invoices.
          </p>
        </div>
        <button className="btn btn-secondary" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {data && (
        <div className="stack" style={{ gap: 20 }}>
          {/* KPI Cards */}
          <div className="kpi-grid">
            <div className="card kpi-card">
              <div className="kpi-label">
                <FileCheck2 size={15} color="#0f766e" /> Invoices Processed
              </div>
              <div className="kpi-value mono">
                {data.invoices_processed}
                <span className="kpi-sub"> / {data.total_invoices} total</span>
              </div>
            </div>

            <div className="card kpi-card">
              <div className="kpi-label">
                <AlertTriangle size={15} color="#b45309" /> Flagged Invoices
              </div>
              <div className="kpi-value mono">
                {data.total_flagged_invoices}
                <span className="kpi-sub"> ({data.total_flags} flags)</span>
              </div>
            </div>

            <div className="card kpi-card">
              <div className="kpi-label">
                <ShieldAlert size={15} color="#b91c1c" /> Open Money at Risk
              </div>
              <div className="kpi-value mono" style={{ color: '#b91c1c' }}>
                {fmtUsd(data.total_money_at_risk)}
              </div>
            </div>

            <div className="card kpi-card">
              <div className="kpi-label">
                <DollarSign size={15} color="#1d4ed8" /> Total Invoiced
              </div>
              <div className="kpi-value mono">{fmtUsd(data.total_invoiced_amount)}</div>
            </div>
          </div>

          <div className="dash-grid">
            {/* Flags by Rule */}
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Flags by Rule (overlapping)</h2>
              </div>
              <div className="card-body">
                <p style={{ margin: '0 0 12px', color: '#64748b', fontSize: 12.5 }}>
                  Totals per rule may overlap when a single invoice triggers multiple flags.
                </p>
                {data.by_rule.length === 0 ? (
                  <p style={{ margin: 0, color: '#64748b', fontSize: 13.5 }}>No rule flags recorded yet.</p>
                ) : (
                  <div className="stack" style={{ gap: 14 }}>
                    {data.by_rule.map((r) => {
                      const pct = Math.min(100, Math.round((Number(r.amount_at_risk) / maxRuleRisk) * 100));
                      return (
                        <div key={r.rule}>
                          <div className="bar-meta">
                            <span style={{ fontWeight: 600, textTransform: 'uppercase', fontSize: 12 }}>
                              {r.rule.replace('_', ' ')}
                            </span>
                            <span className="mono" style={{ fontSize: 12.5, color: '#334155' }}>
                              {r.flag_count} flag{r.flag_count === 1 ? '' : 's'} · {fmtUsd(r.amount_at_risk)}
                            </span>
                          </div>
                          <div className="bar-track">
                            <div className="bar-fill" style={{ width: `${Math.max(pct, 4)}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Status Breakdown */}
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Status Breakdown</h2>
              </div>
              <div className="card-body">
                <div className="stack" style={{ gap: 10 }}>
                  {STATUS_ORDER.map((st) => {
                    const count = data.by_status[st] ?? 0;
                    const pct = data.total_invoices ? Math.round((count / data.total_invoices) * 100) : 0;
                    return (
                      <div key={st} className="status-row">
                        <StatusBadge status={st} />
                        <div className="bar-track" style={{ flex: 1 }}>
                          <div className="bar-fill bar-fill-teal" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="mono" style={{ minWidth: 32, textAlign: 'right', fontSize: 13 }}>
                          {count}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>

          {/* Top Problem Suppliers */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Building2 size={16} /> Top Problem Suppliers
              </h2>
            </div>
            {data.top_problem_suppliers.length === 0 ? (
              <div className="empty-state" style={{ padding: 32 }}>
                No supplier flags recorded yet.
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Rank</th>
                      <th>Supplier</th>
                      <th className="text-right">Flagged Invoices</th>
                      <th className="text-right">Total Flags</th>
                      <th className="text-right">Money at Risk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.top_problem_suppliers.map((s, idx) => (
                      <tr key={s.vendor_id ?? `unmatched-${idx}`}>
                        <td className="mono">#{idx + 1}</td>
                        <td style={{ fontWeight: 600 }}>{s.vendor_name}</td>
                        <td className="text-right mono">{s.flagged_invoices}</td>
                        <td className="text-right mono">{s.flag_count}</td>
                        <td className="text-right mono" style={{ color: '#b91c1c', fontWeight: 600 }}>
                          {fmtUsd(s.amount_at_risk)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
