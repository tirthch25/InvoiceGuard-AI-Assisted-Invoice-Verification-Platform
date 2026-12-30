import { useEffect, useState, type FormEvent } from 'react';
import { Building2, ClipboardList, PackageCheck, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { createGRN, createPO, createVendor, listGRNs, listPOs, listVendors } from './api';
import type { AdminVendor, GRNRecord, PODetail } from './types';

type Tab = 'vendors' | 'pos' | 'grns';

interface DraftPOLine {
  item_code: string;
  description: string;
  quantity: string;
  unit_price: string;
}

interface DraftGRNLine {
  po_line_id: number | null;
  item_code: string;
  description: string;
  quantity_received: string;
}

const TODAY = () => new Date().toISOString().slice(0, 10);

export function VendorsPage() {
  const [tab, setTab] = useState<Tab>('vendors');
  const [vendors, setVendors] = useState<AdminVendor[]>([]);
  const [pos, setPos] = useState<PODetail[]>([]);
  const [grns, setGrns] = useState<GRNRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Vendor form
  const [vendorName, setVendorName] = useState('');
  const [vendorTaxId, setVendorTaxId] = useState('');

  // PO form
  const [poNumber, setPoNumber] = useState('');
  const [poVendorId, setPoVendorId] = useState('');
  const [poDate, setPoDate] = useState(TODAY());
  const [poCurrency, setPoCurrency] = useState('USD');
  const [poLines, setPoLines] = useState<DraftPOLine[]>([
    { item_code: '', description: '', quantity: '1', unit_price: '0.00' },
  ]);

  // GRN form
  const [grnNumber, setGrnNumber] = useState('');
  const [grnPoId, setGrnPoId] = useState('');
  const [grnDate, setGrnDate] = useState(TODAY());
  const [grnLines, setGrnLines] = useState<DraftGRNLine[]>([]);

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const [vList, pList, gList] = await Promise.all([listVendors(), listPOs(), listGRNs()]);
      setVendors(vList);
      setPos(pList);
      setGrns(gList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  function selectGrnPo(poIdStr: string) {
    setGrnPoId(poIdStr);
    const chosen = pos.find((p) => String(p.id) === poIdStr);
    if (!chosen) {
      setGrnLines([]);
      return;
    }
    setGrnLines(
      chosen.lines.map((ln) => ({
        po_line_id: ln.id,
        item_code: ln.item_code || '',
        description: ln.description,
        quantity_received: ln.quantity,
      })),
    );
  }

  async function handleAddVendor(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createVendor(vendorName, vendorTaxId);
      setVendorName('');
      setVendorTaxId('');
      setNotice(`Added vendor "${created.name}". Now create its PO and GRN to enable full 3-way matching.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add vendor.');
    } finally {
      setSaving(false);
    }
  }

  async function handleAddPO(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const validLines = poLines.filter((l) => l.description.trim());
      if (!poVendorId) throw new Error('Select a vendor.');
      if (validLines.length === 0) throw new Error('Add at least one line item.');
      const created = await createPO({
        po_number: poNumber.trim(),
        vendor_id: Number(poVendorId),
        order_date: poDate,
        currency: poCurrency.trim().toUpperCase() || 'USD',
        lines: validLines.map((l) => ({
          item_code: l.item_code.trim() || null,
          description: l.description.trim(),
          quantity: l.quantity.trim(),
          unit_price: l.unit_price.trim(),
        })),
      });
      setPoNumber('');
      setPoLines([{ item_code: '', description: '', quantity: '1', unit_price: '0.00' }]);
      setNotice(`Created PO ${created.po_number} (${created.currency} ${created.total_amount}). Next, record its GRN when goods arrive.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create PO.');
    } finally {
      setSaving(false);
    }
  }

  async function handleAddGRN(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (!grnPoId) throw new Error('Select a purchase order.');
      if (grnLines.length === 0) throw new Error('No PO lines to receive.');
      const created = await createGRN({
        grn_number: grnNumber.trim(),
        po_id: Number(grnPoId),
        received_date: grnDate,
        lines: grnLines.map((l) => ({
          po_line_id: l.po_line_id,
          item_code: l.item_code.trim() || null,
          description: l.description.trim(),
          quantity_received: l.quantity_received.trim(),
        })),
      });
      setGrnNumber('');
      setGrnPoId('');
      setGrnLines([]);
      setNotice(`Recorded GRN ${created.grn_number} for PO ${created.po_number}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record GRN.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <Building2 size={22} color="#0f766e" /> Vendors &amp; Orders
          </h1>
          <p className="page-subtitle">
            Register approved suppliers, create Purchase Orders (what we ordered), and log Goods Receipts (what arrived).
          </p>
        </div>
        <button className="btn btn-secondary" onClick={() => void loadAll()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin' : ''} /> Refresh
        </button>
      </div>

      <div className="filter-bar">
        <button className={`filter-chip ${tab === 'vendors' ? 'active' : ''}`} onClick={() => setTab('vendors')}>
          <Building2 size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Vendors ({vendors.length})
        </button>
        <button className={`filter-chip ${tab === 'pos' ? 'active' : ''}`} onClick={() => setTab('pos')}>
          <ClipboardList size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Purchase Orders ({pos.length})
        </button>
        <button className={`filter-chip ${tab === 'grns' ? 'active' : ''}`} onClick={() => setTab('grns')}>
          <PackageCheck size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Goods Receipts ({grns.length})
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      {tab === 'vendors' && (
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title"><Plus size={15} /> Add Vendor</h2>
            </div>
            <div className="card-body">
              <form className="form-grid" style={{ alignItems: 'end' }} onSubmit={handleAddVendor}>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Vendor Name</label>
                  <input
                    placeholder="e.g. TechVision Distributors Pvt Ltd"
                    value={vendorName}
                    onChange={(e) => setVendorName(e.target.value)}
                    required
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Tax ID / GSTIN</label>
                  <input
                    placeholder="e.g. 27AABCT1234F1Z5"
                    value={vendorTaxId}
                    onChange={(e) => setVendorTaxId(e.target.value)}
                  />
                </div>
                <button className="btn btn-primary" type="submit" disabled={saving}>
                  <Plus size={15} /> Add Vendor
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Registered Vendors ({vendors.length})</h2>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Vendor Name</th>
                    <th>Tax ID</th>
                    <th className="text-right">POs</th>
                    <th className="text-right">Invoices</th>
                  </tr>
                </thead>
                <tbody>
                  {vendors.map((v) => (
                    <tr key={v.id}>
                      <td className="mono">#{v.id}</td>
                      <td style={{ fontWeight: 500 }}>{v.name}</td>
                      <td className="mono">{v.tax_id || '—'}</td>
                      <td className="text-right mono">{v.po_count}</td>
                      <td className="text-right mono">{v.invoice_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'pos' && (
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title"><Plus size={15} /> Create Purchase Order</h2>
            </div>
            <div className="card-body">
              <form onSubmit={handleAddPO}>
                <div className="form-grid" style={{ marginBottom: 14 }}>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>PO Number</label>
                    <input
                      placeholder="e.g. PO-TV-2026-01"
                      value={poNumber}
                      onChange={(e) => setPoNumber(e.target.value)}
                      required
                    />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Vendor</label>
                    <select value={poVendorId} onChange={(e) => setPoVendorId(e.target.value)} required>
                      <option value="">Select vendor…</option>
                      {vendors.map((v) => (
                        <option key={v.id} value={v.id}>{v.name}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Order Date</label>
                    <input type="date" value={poDate} onChange={(e) => setPoDate(e.target.value)} required />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Currency</label>
                    <input
                      value={poCurrency}
                      maxLength={3}
                      onChange={(e) => setPoCurrency(e.target.value.toUpperCase())}
                      required
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <span style={{ fontSize: 12, fontWeight: 600, color: '#334155', textTransform: 'uppercase' }}>
                    Ordered Line Items
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setPoLines((p) => [...p, { item_code: '', description: '', quantity: '1', unit_price: '0.00' }])}
                  >
                    <Plus size={13} /> Add Line
                  </button>
                </div>

                <div className="table-wrap" style={{ marginBottom: 14 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Item Code</th>
                        <th>Description</th>
                        <th>Qty</th>
                        <th>Agreed Unit Price</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {poLines.map((ln, idx) => (
                        <tr key={idx}>
                          <td>
                            <input
                              className="lines-input mono"
                              placeholder="Optional"
                              value={ln.item_code}
                              onChange={(e) => setPoLines((p) => p.map((r, i) => (i === idx ? { ...r, item_code: e.target.value } : r)))}
                            />
                          </td>
                          <td>
                            <input
                              className="lines-input"
                              placeholder="Item description"
                              value={ln.description}
                              required
                              onChange={(e) => setPoLines((p) => p.map((r, i) => (i === idx ? { ...r, description: e.target.value } : r)))}
                            />
                          </td>
                          <td>
                            <input
                              className="lines-input mono"
                              style={{ width: 80 }}
                              value={ln.quantity}
                              required
                              onChange={(e) => setPoLines((p) => p.map((r, i) => (i === idx ? { ...r, quantity: e.target.value } : r)))}
                            />
                          </td>
                          <td>
                            <input
                              className="lines-input mono"
                              style={{ width: 110 }}
                              value={ln.unit_price}
                              required
                              onChange={(e) => setPoLines((p) => p.map((r, i) => (i === idx ? { ...r, unit_price: e.target.value } : r)))}
                            />
                          </td>
                          <td>
                            {poLines.length > 1 && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => setPoLines((p) => p.filter((_, i) => i !== idx))}
                              >
                                <Trash2 size={13} />
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <button className="btn btn-primary" type="submit" disabled={saving}>
                  <Plus size={15} /> Create Purchase Order
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Purchase Orders ({pos.length})</h2>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>PO #</th>
                    <th>Vendor</th>
                    <th>Order Date</th>
                    <th className="text-right">Lines</th>
                    <th className="text-right">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {pos.map((po) => (
                    <tr key={po.id}>
                      <td className="mono" style={{ fontWeight: 600 }}>{po.po_number}</td>
                      <td>{po.vendor_name}</td>
                      <td className="mono">{po.order_date}</td>
                      <td className="text-right mono">{po.lines.length}</td>
                      <td className="text-right mono">
                        {po.currency} {Number(po.total_amount).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'grns' && (
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title"><Plus size={15} /> Record Goods Receipt (GRN)</h2>
            </div>
            <div className="card-body">
              <form onSubmit={handleAddGRN}>
                <div className="form-grid" style={{ marginBottom: 14 }}>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>GRN Number</label>
                    <input
                      placeholder="e.g. GRN-TV-2026-01"
                      value={grnNumber}
                      onChange={(e) => setGrnNumber(e.target.value)}
                      required
                    />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Purchase Order</label>
                    <select value={grnPoId} onChange={(e) => selectGrnPo(e.target.value)} required>
                      <option value="">Select PO to auto-fill lines…</option>
                      {pos.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.po_number} — {p.vendor_name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Received Date</label>
                    <input type="date" value={grnDate} onChange={(e) => setGrnDate(e.target.value)} required />
                  </div>
                </div>

                {grnLines.length > 0 && (
                  <div className="table-wrap" style={{ marginBottom: 14 }}>
                    <table>
                      <thead>
                        <tr>
                          <th>Item Code</th>
                          <th>Description</th>
                          <th>Quantity Received</th>
                        </tr>
                      </thead>
                      <tbody>
                        {grnLines.map((ln, idx) => (
                          <tr key={idx}>
                            <td className="mono">{ln.item_code || '—'}</td>
                            <td>{ln.description}</td>
                            <td>
                              <input
                                className="lines-input mono"
                                style={{ width: 96 }}
                                value={ln.quantity_received}
                                required
                                onChange={(e) =>
                                  setGrnLines((p) =>
                                    p.map((r, i) => (i === idx ? { ...r, quantity_received: e.target.value } : r)),
                                  )
                                }
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <button className="btn btn-primary" type="submit" disabled={saving || grnLines.length === 0}>
                  <PackageCheck size={15} /> Record Goods Receipt
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Goods Receipts ({grns.length})</h2>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>GRN #</th>
                    <th>PO #</th>
                    <th>Received Date</th>
                    <th className="text-right">Lines</th>
                  </tr>
                </thead>
                <tbody>
                  {grns.map((g) => (
                    <tr key={g.id}>
                      <td className="mono" style={{ fontWeight: 600 }}>{g.grn_number}</td>
                      <td className="mono">{g.po_number}</td>
                      <td className="mono">{g.received_date}</td>
                      <td className="text-right mono">{g.line_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
