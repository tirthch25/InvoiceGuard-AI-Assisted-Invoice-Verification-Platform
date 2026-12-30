import type {
  AdminAuditEntry,
  AdminPO,
  AdminUser,
  AdminVendor,
  DashboardSummary,
  InvoiceDetail,
  InvoiceListResponse,
  InvoiceStatus,
  InvoiceUploadResponse,
  User,
  UserRole,
} from './types';

const TOKEN_KEY = 'invoiceguard_jwt';
const API_BASE = '/api';

export function getStoredToken(): string | null {
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === 'string') {
        message = data.detail;
      }
    } catch {
      // Keep default HTTP message
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export async function login(email: string, password: string): Promise<{ access_token: string; user: User }> {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

export async function fetchMe(): Promise<User> {
  return request('/auth/me');
}

export async function listInvoices(status?: InvoiceStatus): Promise<InvoiceListResponse> {
  const query = status ? `?status=${encodeURIComponent(status)}&limit=100` : '?limit=100';
  return request(`/invoices${query}`);
}

export async function uploadInvoices(files: File[]): Promise<InvoiceUploadResponse[]> {
  const form = new FormData();
  for (const f of files) {
    form.append('files', f);
  }
  return request('/invoices', { method: 'POST', body: form });
}

export async function getInvoice(id: number): Promise<InvoiceDetail> {
  return request(`/invoices/${id}`);
}

export async function fetchInvoiceFile(id: number): Promise<{ url: string; contentType: string }> {
  const token = getStoredToken();
  const res = await fetch(`${API_BASE}/invoices/${id}/file`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new ApiError(res.status, `Could not load document (${res.status})`);
  }
  const contentType = res.headers.get('content-type') || 'application/octet-stream';
  const blob = await res.blob();
  return { url: URL.createObjectURL(blob), contentType };
}

export interface CorrectionPayload {
  po_number?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  currency?: string;
  subtotal?: string | null;
  tax_amount?: string | null;
  total_amount?: string | null;
  lines?: Array<{
    item_code: string | null;
    description: string;
    quantity: string | null;
    unit_price: string | null;
    line_total: string | null;
  }>;
}

export async function patchInvoice(id: number, payload: CorrectionPayload): Promise<InvoiceDetail> {
  return request(`/invoices/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function retryInvoice(id: number): Promise<InvoiceUploadResponse> {
  return request(`/invoices/${id}/retry`, { method: 'POST' });
}

export async function fetchDashboardSummary(): Promise<DashboardSummary> {
  return request('/dashboard/summary');
}

export async function adminListUsers(): Promise<AdminUser[]> {
  return request('/admin/users');
}

export async function adminCreateUser(email: string, password: string, role: UserRole): Promise<AdminUser> {
  return request('/admin/users', {
    method: 'POST',
    body: JSON.stringify({ email, password, role }),
  });
}

export async function adminUpdateUserRole(userId: number, role: UserRole): Promise<AdminUser> {
  return request(`/admin/users/${userId}/role`, {
    method: 'PATCH',
    body: JSON.stringify({ role }),
  });
}

export async function adminListVendors(): Promise<AdminVendor[]> {
  return request('/admin/vendors');
}

export async function adminCreateVendor(name: string, taxId?: string): Promise<AdminVendor> {
  return request('/admin/vendors', {
    method: 'POST',
    body: JSON.stringify({ name, tax_id: taxId?.trim() || null }),
  });
}

export async function adminListPOs(): Promise<AdminPO[]> {
  return request('/admin/purchase-orders');
}

export async function adminListAuditLog(action?: string): Promise<AdminAuditEntry[]> {
  const query = action?.trim() ? `?action=${encodeURIComponent(action.trim())}` : '';
  return request(`/admin/audit-log${query}`);
}

export async function decideInvoice(
  id: number,
  decision: 'approved' | 'rejected' | 'on_hold',
  note?: string,
): Promise<InvoiceDetail> {
  return request(`/invoices/${id}/decision`, {
    method: 'POST',
    body: JSON.stringify({ decision, note: note?.trim() || undefined }),
  });
}
