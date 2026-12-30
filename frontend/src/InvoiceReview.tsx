import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  FileText,
  History,
  PauseCircle,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  XCircle,
} from 'lucide-react';
import { decideInvoice, fetchInvoiceFile, getInvoice, patchInvoice, retryInvoice } from './api';
import { StatusBadge } from './StatusBadge';
import type { InvoiceDetail, InvoiceLine, User } from './types';

interface Props {
  invoiceId: number;
  user: User;
  onBack: () => void;
}

function fmtMoney(val: string | null | undefined, currency = 'USD'): string {
  if (val === null || val === undefined || val === '') return '—';
  const num = Number(val);
  if (Number.isNaN(num)) return val;
  return `${currency === 'USD' ? '$' : `${currency} `}${num.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function InvoiceReview({ invoiceId, user, onBack }: Props) {
  const [invoice, setInvoice] = useState<InvoiceDetail | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [fileType, setFileType] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Editable form state
  const [poNumber, setPoNumber] = useState('');
  const [invoiceNumber, setInvoiceNumber] = useState('');
  const [invoiceDate, setInvoiceDate] = useState('');
  const [currency, setCurrency] = useState('USD');
  const [subtotal, setSubtotal] = useState('');
  const [taxAmount, setTaxAmount] = useState('');
  const [totalAmount, setTotalAmount] = useState('');
  const [lines, setLines] = useState<InvoiceLine[]>([]);
  const [decisionNote, setDecisionNote] = useState('');

  function syncForm(data: InvoiceDetail) {
    setInvoice(data);
    setPoNumber('');
    setInvoiceNumber(data.invoice_number || '');
    setInvoiceDate(data.invoice_date || '');
    setCurrency(data.currency || 'USD');
    setSubtotal(data.subtotal || '');
    setTaxAmount(data.tax_amount || '');
    setTotalAmount(data.total_amount || '');
    setLines(data.lines.map((l) => ({ ...l })));
  }

  async function loadAll(silent = false) {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const data = await getInvoice(invoiceId);
      syncForm(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load invoice.');
    } finally {
      if (!silent) setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, [invoiceId]);

  // Auto-poll while this invoice is uploaded/processing so Retry updates automatically
  useEffect(() => {
    if (!invoice || (invoice.status !== 'uploaded' && invoice.status !== 'processing')) {
      return;
    }
    const timer = window.setInterval(() => {
      void loadAll(true);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [invoice?.status, invoiceId]);

  useEffect(() => {
    let activeUrl: string | null = null;
    fetchInvoiceFile(invoiceId)
      .then(({ url, contentType }) => {
        activeUrl = url;
        setFileUrl(url);
        setFileType(contentType);
      })
      .catch(() => {
        setFileUrl(null);
      });
    return () => {
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [invoiceId]);

  const isTerminal = invoice?.status === 'approved' || invoice?.status === 'rejected';
  const canApproveReject = user.role === 'manager' || user.role === 'admin';
  const canDecide = invoice?.status === 'needs_review' || invoice?.status === 'on_hold';

  async function handleSave() {
    if (!invoice) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload: Parameters<typeof patchInvoice>[1] = {
        invoice_number: invoiceNumber.trim() || null,
        invoice_date: invoiceDate.trim() || null,
        currency: currency.trim().toUpperCase() || 'USD',
        subtotal: subtotal.trim() || null,
        tax_amount: taxAmount.trim() || null,
        total_amount: totalAmount.trim() || null,
        lines: lines
          .filter((l) => l.description.trim())
          .map((l) => ({
            item_code: l.item_code?.trim() || null,
            description: l.description.trim(),
            quantity: l.quantity?.toString().trim() || null,
            unit_price: l.unit_price?.toString().trim() || null,
            line_total: l.line_total?.toString().trim() || null,
          })),
      };
      if (poNumber.trim()) {
        payload.po_number = poNumber.trim();
      }
      const updated = await patchInvoice(invoice.id, payload);
      syncForm(updated);
      setNotice('Corrections saved and all 8 rules re-checked.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save corrections.');
    } finally {
      setBusy(false);
    }
  }

  async function handleDecision(decision: 'approved' | 'rejected' | 'on_hold') {
    if (!invoice) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await decideInvoice(invoice.id, decision, decisionNote);
      syncForm(updated);
      setDecisionNote('');
      setNotice(`Decision recorded: ${decision.replace('_', ' ')}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record decision.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry() {
    if (!invoice) return;
    setBusy(true);
    setError(null);
    try {
      await retryInvoice(invoice.id);
      setNotice('Retry queued.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    } finally {
      setBusy(false);
    }
  }

  function updateLine(idx: number, key: keyof InvoiceLine, value: string) {
    setLines((prev) => prev.map((ln, i) => (i === idx ? { ...ln, [key]: value } : ln)));
  }

  function addLine() {
    setLines((prev) => [
      ...prev,
      { item_code: '', description: '', quantity: '1', unit_price: '0.00', line_total: '0.00' },
    ]);
  }

  function removeLine(idx: number) {
    setLines((prev) => prev.filter((_, i) => i !== idx));
  }

  if (loading && !invoice) {
    return <div className="empty-state">Loading invoice #{invoiceId}…</div>;
  }

  if (!invoice) {
    return (
      <div>
        <button className="btn btn-secondary" onClick={onBack}>
          <ArrowLeft size={15} /> Back to Invoices
        </button>
        {error && <div className="alert alert-error" style={{ marginTop: 16 }}>{error}</div>}
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <button className="btn btn-secondary btn-sm" onClick={onBack} style={{ marginBottom: 10 }}>
            <ArrowLeft size={14} /> Back to Invoices
          </button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <h1 className="page-title">
              Invoice #{invoice.id} · {invoice.original_filename}
            </h1>
            <StatusBadge status={invoice.status} />
          </div>
          <p className="page-subtitle mono">SHA-256: {invoice.file_hash.slice(0, 24)}…</p>
        </div>
        {invoice.status === 'failed' && (
          <button className="btn btn-primary" disabled={busy} onClick={() => void handleRetry()}>
            <RotateCcw size={15} /> Retry Processing
          </button>
        )}
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}
      {(invoice.status === 'uploaded' || invoice.status === 'processing') && (
        <div className="alert alert-info">
          Processing invoice with AI extraction &amp; 3-way matching rules — this screen refreshes automatically.
        </div>
      )}
      {invoice.error_message && (
        <div className="alert alert-error">
          <strong>Processing error:</strong> {invoice.error_message}
        </div>
      )}

      <div className="review-grid">
        {/* Left: original document viewer */}
        <div className="card doc-viewer">
          <div className="card-header">
            <h2 className="card-title">
              <FileText size={16} /> Original Document
            </h2>
          </div>
          {!fileUrl ? (
            <div className="empty-state">Preview unavailable</div>
          ) : fileType.startsWith('image/') ? (
            <div className="doc-img-wrap">
              <img src={fileUrl} alt={invoice.original_filename} />
            </div>
          ) : (
            <iframe className="doc-frame" src={fileUrl} title={invoice.original_filename} />
          )}
        </div>

        {/* Right: flags, editable fields, decisions, audit history */}
        <div className="stack">
          {/* Flags */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <AlertTriangle size={16} color={invoice.flags.length ? '#b91c1c' : '#15803d'} />
                Verification Flags ({invoice.flags.length})
              </h2>
            </div>
            <div className="card-body">
              {invoice.flags.length === 0 ? (
                <div className="alert alert-ok" style={{ marginBottom: 0 }}>
                  <CheckCircle2 size={16} /> No rule violations flagged. Ready for human sign-off.
                </div>
              ) : (
                <div className="stack" style={{ gap: 10 }}>
                  {invoice.flags.map((f) => (
                    <div key={f.id} className="flag-card">
                      <div>
                        <div className="flag-rule">{f.rule.replace('_', ' ')}</div>
                        <div className="flag-meta">
                          <strong>Expected:</strong> {f.expected || '—'}
                          <br />
                          <strong>Actual:</strong> {f.actual || '—'}
                        </div>
                      </div>
                      <div className="flag-risk mono">{fmtMoney(f.amount_at_risk, invoice.currency)}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Editable Extracted Fields */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Extracted Fields</h2>
              {!isTerminal && (
                <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void handleSave()}>
                  <Save size={14} /> Save & Re-Check
                </button>
              )}
            </div>
            <div className="card-body">
              <div className="form-grid">
                <div className="field">
                  <label>Invoice #</label>
                  <input
                    value={invoiceNumber}
                    disabled={isTerminal}
                    onChange={(e) => setInvoiceNumber(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Invoice Date</label>
                  <input
                    type="date"
                    value={invoiceDate}
                    disabled={isTerminal}
                    onChange={(e) => setInvoiceDate(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Link PO # {invoice.po_id ? `(linked #${invoice.po_id})` : '(none)'}</label>
                  <input
                    placeholder="e.g. PO-2026-4101"
                    value={poNumber}
                    disabled={isTerminal}
                    onChange={(e) => setPoNumber(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Currency</label>
                  <input
                    value={currency}
                    maxLength={3}
                    disabled={isTerminal}
                    onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                  />
                </div>
                <div className="field">
                  <label>Subtotal</label>
                  <input
                    className="mono"
                    value={subtotal}
                    disabled={isTerminal}
                    onChange={(e) => setSubtotal(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Tax Amount</label>
                  <input
                    className="mono"
                    value={taxAmount}
                    disabled={isTerminal}
                    onChange={(e) => setTaxAmount(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Total Amount</label>
                  <input
                    className="mono"
                    value={totalAmount}
                    disabled={isTerminal}
                    onChange={(e) => setTotalAmount(e.target.value)}
                  />
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '16px 0 8px' }}>
                <div style={{ fontSize: 12, fontWeight: 600, color: '#334155', textTransform: 'uppercase' }}>
                  Line Items ({lines.length})
                </div>
                {!isTerminal && (
                  <button className="btn btn-secondary btn-sm" onClick={addLine}>
                    <Plus size={13} /> Add Line
                  </button>
                )}
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Description</th>
                      <th>Qty</th>
                      <th>Unit Price</th>
                      <th>Line Total</th>
                      <th>Match</th>
                      {!isTerminal && <th />}
                    </tr>
                  </thead>
                  <tbody>
                    {lines.map((ln, idx) => (
                      <tr key={ln.id ?? `new-${idx}`}>
                        <td>
                          <input
                            className="lines-input mono"
                            style={{ width: 88 }}
                            value={ln.item_code || ''}
                            disabled={isTerminal}
                            onChange={(e) => updateLine(idx, 'item_code', e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            className="lines-input"
                            style={{ minWidth: 160 }}
                            value={ln.description}
                            disabled={isTerminal}
                            onChange={(e) => updateLine(idx, 'description', e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            className="lines-input mono"
                            style={{ width: 64 }}
                            value={ln.quantity || ''}
                            disabled={isTerminal}
                            onChange={(e) => updateLine(idx, 'quantity', e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            className="lines-input mono"
                            style={{ width: 84 }}
                            value={ln.unit_price || ''}
                            disabled={isTerminal}
                            onChange={(e) => updateLine(idx, 'unit_price', e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            className="lines-input mono"
                            style={{ width: 88 }}
                            value={ln.line_total || ''}
                            disabled={isTerminal}
                            onChange={(e) => updateLine(idx, 'line_total', e.target.value)}
                          />
                        </td>
                        <td style={{ fontSize: 11.5, color: '#475569' }}>
                          {ln.match_method ? `${ln.match_method} (${ln.confidence || '—'})` : '—'}
                        </td>
                        {!isTerminal && (
                          <td>
                            <button
                              className="btn btn-secondary btn-sm"
                              title="Remove line"
                              onClick={() => removeLine(idx)}
                            >
                              <Trash2 size={13} />
                            </button>
                          </td>
                        )}
                      </tr>
                    ))}
                    {lines.length === 0 && (
                      <tr>
                        <td colSpan={7} style={{ color: '#64748b', textAlign: 'center' }}>
                          No extracted line items yet. Click “Add Line” or configure AI extraction.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Decision Panel */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Human Decision</h2>
            </div>
            <div className="card-body">
              {!canDecide ? (
                <div className="alert alert-info" style={{ marginBottom: 0 }}>
                  Final decision is locked (current status: <strong>{invoice.status}</strong>).
                </div>
              ) : (
                <>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Decision Note (optional)</label>
                    <textarea
                      rows={2}
                      placeholder="Explain why you approved, held, or rejected this invoice…"
                      value={decisionNote}
                      onChange={(e) => setDecisionNote(e.target.value)}
                    />
                  </div>
                  <div className="decision-bar">
                    <button
                      className="btn btn-approve"
                      disabled={busy || !canApproveReject}
                      title={!canApproveReject ? 'Manager or admin role required' : undefined}
                      onClick={() => void handleDecision('approved')}
                    >
                      <CheckCircle2 size={15} /> Approve
                    </button>
                    <button
                      className="btn btn-hold"
                      disabled={busy}
                      onClick={() => void handleDecision('on_hold')}
                    >
                      <PauseCircle size={15} /> Put on Hold
                    </button>
                    <button
                      className="btn btn-reject"
                      disabled={busy || !canApproveReject}
                      title={!canApproveReject ? 'Manager or admin role required' : undefined}
                      onClick={() => void handleDecision('rejected')}
                    >
                      <XCircle size={15} /> Reject
                    </button>
                    {!canApproveReject && (
                      <span style={{ fontSize: 12.5, color: '#64748b' }}>
                        Clerk accounts can place invoices on hold; manager or admin required to approve/reject.
                      </span>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>

          {/* Audit Timeline */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <History size={16} /> Audit History ({invoice.audit_entries.length})
              </h2>
            </div>
            <div className="card-body">
              {invoice.audit_entries.length === 0 ? (
                <p style={{ color: '#64748b', margin: 0, fontSize: 13 }}>No audit events recorded.</p>
              ) : (
                <div className="timeline">
                  {invoice.audit_entries.map((e) => (
                    <div key={e.id} className="timeline-item">
                      <div className="timeline-head">
                        <span>{e.action.replace(/_/g, ' ')}</span>
                        <span className="timeline-time">
                          {e.user_id ? `user #${e.user_id}` : 'system'} ·{' '}
                          {new Date(e.created_at).toLocaleString()}
                        </span>
                      </div>
                      {e.old_value && (
                        <div className="timeline-diff mono">Old: {JSON.stringify(e.old_value)}</div>
                      )}
                      {e.new_value && (
                        <div className="timeline-diff mono">New: {JSON.stringify(e.new_value)}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
