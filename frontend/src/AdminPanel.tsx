import { useEffect, useState, type FormEvent } from 'react';
import { Building2, History, Plus, RefreshCw, Shield, Users } from 'lucide-react';
import {
  adminCreateUser,
  adminCreateVendor,
  adminListAuditLog,
  adminListPOs,
  adminListUsers,
  adminListVendors,
  adminUpdateUserRole,
} from './api';
import type { AdminAuditEntry, AdminPO, AdminUser, AdminVendor, User, UserRole } from './types';

type Tab = 'users' | 'vendors' | 'audit';

export function AdminPanel({ currentUser }: { currentUser: User }) {
  const [tab, setTab] = useState<Tab>('users');
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [vendors, setVendors] = useState<AdminVendor[]>([]);
  const [pos, setPos] = useState<AdminPO[]>([]);
  const [audit, setAudit] = useState<AdminAuditEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create user form
  const [newEmail, setNewEmail] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState<UserRole>('clerk');

  // Create vendor form
  const [vendorName, setVendorName] = useState('');
  const [vendorTaxId, setVendorTaxId] = useState('');

  // Audit filter
  const [actionFilter, setActionFilter] = useState('');

  async function loadTab(target: Tab = tab) {
    setLoading(true);
    setError(null);
    try {
      if (target === 'users') {
        setUsers(await adminListUsers());
      } else if (target === 'vendors') {
        const [vList, pList] = await Promise.all([adminListVendors(), adminListPOs()]);
        setVendors(vList);
        setPos(pList);
      } else {
        setAudit(await adminListAuditLog(actionFilter));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load admin data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadTab(tab);
  }, [tab]);

  async function handleCreateUser(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await adminCreateUser(newEmail, newPassword, newRole);
      setNewEmail('');
      setNewPassword('');
      setNewRole('clerk');
      setNotice(`Created user ${created.email} (${created.role}).`);
      await loadTab('users');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create user.');
    }
  }

  async function handleRoleChange(userId: number, role: UserRole) {
    setError(null);
    setNotice(null);
    try {
      const updated = await adminUpdateUserRole(userId, role);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setNotice(`Updated ${updated.email} to role '${updated.role}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Role update failed.');
    }
  }

  async function handleCreateVendor(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await adminCreateVendor(vendorName, vendorTaxId);
      setVendorName('');
      setVendorTaxId('');
      setNotice(`Added vendor ${created.name}.`);
      await loadTab('vendors');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add vendor.');
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <Shield size={22} color="#0f766e" /> Admin Panel
          </h1>
          <p className="page-subtitle">
            Manage user accounts & roles, master vendors, purchase orders, and global audit history.
          </p>
        </div>
        <button className="btn btn-secondary" onClick={() => void loadTab()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      <div className="filter-bar">
        <button className={`filter-chip ${tab === 'users' ? 'active' : ''}`} onClick={() => setTab('users')}>
          <Users size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Users
        </button>
        <button className={`filter-chip ${tab === 'vendors' ? 'active' : ''}`} onClick={() => setTab('vendors')}>
          <Building2 size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Vendors & POs
        </button>
        <button className={`filter-chip ${tab === 'audit' ? 'active' : ''}`} onClick={() => setTab('audit')}>
          <History size={13} style={{ verticalAlign: -2, marginRight: 5 }} /> Global Audit Log
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      {tab === 'users' && (
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Plus size={15} /> Create User Account
              </h2>
            </div>
            <div className="card-body">
              <form className="form-grid" style={{ alignItems: 'end' }} onSubmit={handleCreateUser}>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Email</label>
                  <input
                    type="email"
                    placeholder="user@invoiceguard.local"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    required
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Password (min 6 chars)</label>
                  <input
                    type="password"
                    minLength={6}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Role</label>
                  <select value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)}>
                    <option value="clerk">clerk</option>
                    <option value="manager">manager</option>
                    <option value="admin">admin</option>
                  </select>
                </div>
                <button className="btn btn-primary" type="submit">
                  <Plus size={15} /> Add User
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Users ({users.length})</h2>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="mono">#{u.id}</td>
                      <td style={{ fontWeight: 500 }}>
                        {u.email}{' '}
                        {u.id === currentUser.id && (
                          <span style={{ color: '#0f766e', fontSize: 12 }}>(you)</span>
                        )}
                      </td>
                      <td>
                        <select
                          className="lines-input"
                          style={{ width: 130 }}
                          value={u.role}
                          disabled={u.id === currentUser.id}
                          onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                        >
                          <option value="clerk">clerk</option>
                          <option value="manager">manager</option>
                          <option value="admin">admin</option>
                        </select>
                      </td>
                      <td style={{ color: '#64748b', fontSize: 12.5 }}>
                        {new Date(u.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'vendors' && (
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Plus size={15} /> Add Vendor
              </h2>
            </div>
            <div className="card-body">
              <form className="form-grid" style={{ alignItems: 'end' }} onSubmit={handleCreateVendor}>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Vendor Name</label>
                  <input
                    placeholder="Acme Industrial Supply"
                    value={vendorName}
                    onChange={(e) => setVendorName(e.target.value)}
                    required
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Tax ID (optional)</label>
                  <input
                    placeholder="TX-1234567"
                    value={vendorTaxId}
                    onChange={(e) => setVendorTaxId(e.target.value)}
                  />
                </div>
                <button className="btn btn-primary" type="submit">
                  <Plus size={15} /> Add Vendor
                </button>
              </form>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Vendors ({vendors.length})</h2>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Name</th>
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
                  {vendors.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: '#64748b' }}>
                        No vendors yet. Add one above or load the CSV catalog.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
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
                      <td className="text-right mono">{po.line_count}</td>
                      <td className="text-right mono">
                        ${Number(po.total_amount).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                      </td>
                    </tr>
                  ))}
                  {pos.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', color: '#64748b' }}>
                        No purchase orders loaded yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'audit' && (
        <div className="card">
          <div className="card-header" style={{ flexWrap: 'wrap', gap: 10 }}>
            <h2 className="card-title">Global Audit Log ({audit.length})</h2>
            <div style={{ display: 'flex', gap: 8 }}>
              <input
                className="lines-input"
                style={{ width: 210 }}
                placeholder="Filter action (e.g. invoice_approved)"
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
              />
              <button className="btn btn-secondary btn-sm" onClick={() => void loadTab('audit')}>
                Filter
              </button>
            </div>
          </div>
          <div className="card-body">
            {audit.length === 0 ? (
              <p style={{ margin: 0, color: '#64748b', fontSize: 13.5 }}>No matching audit entries.</p>
            ) : (
              <div className="timeline">
                {audit.map((entry) => (
                  <div key={entry.id} className="timeline-item">
                    <div className="timeline-head">
                      <span>
                        {entry.action.replace(/_/g, ' ')}
                        {entry.invoice_id ? ` · Invoice #${entry.invoice_id}` : ''}
                      </span>
                      <span className="timeline-time">
                        {entry.user_email || 'system'} · {new Date(entry.created_at).toLocaleString()}
                      </span>
                    </div>
                    {entry.old_value && (
                      <div className="timeline-diff mono">Old: {JSON.stringify(entry.old_value)}</div>
                    )}
                    {entry.new_value && (
                      <div className="timeline-diff mono">New: {JSON.stringify(entry.new_value)}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
