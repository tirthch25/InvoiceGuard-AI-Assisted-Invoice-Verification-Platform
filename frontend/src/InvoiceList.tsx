import { useEffect, useRef, useState, type DragEvent } from 'react';
import { FileText, RefreshCw, UploadCloud } from 'lucide-react';
import { listInvoices, uploadInvoices } from './api';
import { StatusBadge } from './StatusBadge';
import type { InvoiceStatus, InvoiceSummary } from './types';

const FILTERS: Array<{ value: InvoiceStatus | 'all'; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'needs_review', label: 'Needs Review' },
  { value: 'uploaded', label: 'Uploaded' },
  { value: 'processing', label: 'Processing' },
  { value: 'on_hold', label: 'On Hold' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'failed', label: 'Failed' },
];

function formatMoney(amount: string | null, currency: string): string {
  if (amount === null) return '—';
  const num = Number(amount);
  if (Number.isNaN(num)) return amount;
  return `${currency === 'USD' ? '$' : `${currency} `}${num.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

interface Props {
  onSelect: (id: number) => void;
}

export function InvoiceList({ onSelect }: Props) {
  const [items, setItems] = useState<InvoiceSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState<InvoiceStatus | 'all'>('all');
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  async function load(silent = false) {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const res = await listInvoices(statusFilter === 'all' ? undefined : statusFilter);
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load invoices.');
    } finally {
      if (!silent) setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [statusFilter]);

  // Auto-poll while any invoice is queued or processing
  useEffect(() => {
    const busy = items.some((i) => i.status === 'uploaded' || i.status === 'processing');
    if (!busy) return;
    const timer = window.setInterval(() => void load(true), 3000);
    return () => window.clearInterval(timer);
  }, [items, statusFilter]);

  async function handleFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const uploaded = await uploadInvoices(Array.from(fileList));
      setNotice(`Uploaded ${uploaded.length} invoice(s) for verification.`);
      await load(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    void handleFiles(e.dataTransfer.files);
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Invoices</h1>
          <p className="page-subtitle">
            {total} invoice{total === 1 ? '' : 's'} tracked — click any row to inspect document, flags, and audit history.
          </p>
        </div>
        <button className="btn btn-secondary" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      <div
        className={`dropzone ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <UploadCloud size={24} color="#0f766e" />
          <div>
            <div style={{ fontWeight: 600, fontSize: 14 }}>Upload supplier invoices</div>
            <div style={{ color: '#64748b', fontSize: 12.5 }}>
              Drag & drop PDF, PNG, or JPG files here (up to 10 MB each). Stored securely in private storage.
            </div>
          </div>
        </div>
        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
            multiple
            hidden
            onChange={(e) => void handleFiles(e.target.files)}
          />
          <button
            className="btn btn-primary"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            <UploadCloud size={15} />
            {uploading ? 'Uploading…' : 'Choose Files'}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="filter-bar">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            className={`filter-chip ${statusFilter === f.value ? 'active' : ''}`}
            onClick={() => setStatusFilter(f.value)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="card">
        {items.length === 0 && !loading ? (
          <div className="empty-state">
            <FileText size={32} color="#94a3b8" />
            <h3>No invoices yet</h3>
            <p style={{ margin: 0, fontSize: 13.5 }}>
              Upload PDF or scanned image invoices above to run 3-way matching.
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Document</th>
                  <th>Invoice #</th>
                  <th>Date</th>
                  <th className="text-right">Total</th>
                  <th>Status</th>
                  <th>Flags</th>
                  <th>Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {items.map((inv) => (
                  <tr key={inv.id} className="clickable" onClick={() => onSelect(inv.id)}>
                    <td className="mono">#{inv.id}</td>
                    <td style={{ fontWeight: 500 }}>{inv.original_filename}</td>
                    <td className="mono">{inv.invoice_number || '—'}</td>
                    <td className="mono">{inv.invoice_date || '—'}</td>
                    <td className="text-right mono">{formatMoney(inv.total_amount, inv.currency)}</td>
                    <td>
                      <StatusBadge status={inv.status} />
                    </td>
                    <td>
                      <span className={`flag-pill ${inv.flag_count === 0 ? 'flag-pill-zero' : ''}`}>
                        {inv.flag_count}
                      </span>
                    </td>
                    <td style={{ color: '#64748b', fontSize: 12.5 }}>
                      {new Date(inv.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
