export type UserRole = 'clerk' | 'manager' | 'admin';

export type InvoiceStatus =
  | 'uploaded'
  | 'processing'
  | 'needs_review'
  | 'approved'
  | 'rejected'
  | 'on_hold'
  | 'failed';

export interface User {
  id: number;
  email: string;
  role: UserRole;
}

export interface InvoiceLine {
  id?: number;
  item_code: string | null;
  description: string;
  quantity: string | null;
  unit_price: string | null;
  line_total: string | null;
  matched_po_line_id?: number | null;
  match_method?: string | null;
  confidence?: string | null;
}

export interface Flag {
  id: number;
  rule: string;
  expected: string | null;
  actual: string | null;
  amount_at_risk: string;
  resolved: boolean;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  user_id: number | null;
  action: string;
  old_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  created_at: string;
}

export interface InvoiceSummary {
  id: number;
  original_filename: string;
  status: InvoiceStatus;
  file_hash: string;
  vendor_id: number | null;
  po_id: number | null;
  invoice_number: string | null;
  invoice_date: string | null;
  currency: string;
  total_amount: string | null;
  flag_count: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  subtotal: string | null;
  tax_amount: string | null;
  lines: InvoiceLine[];
  flags: Flag[];
  audit_entries: AuditEntry[];
}

export interface InvoiceListResponse {
  total: number;
  items: InvoiceSummary[];
}

export interface InvoiceUploadResponse {
  invoice: InvoiceSummary;
  dispatch_mode: string;
}

export interface RuleSummary {
  rule: string;
  flag_count: number;
  invoice_count: number;
  amount_at_risk: string;
}

export interface ProblemSupplier {
  vendor_id: number | null;
  vendor_name: string;
  flagged_invoices: number;
  flag_count: number;
  amount_at_risk: string;
}

export interface DashboardSummary {
  total_invoices: number;
  invoices_processed: number;
  total_flagged_invoices: number;
  total_flags: number;
  total_invoiced_amount: string;
  total_money_at_risk: string;
  by_status: Record<string, number>;
  by_rule: RuleSummary[];
  top_problem_suppliers: ProblemSupplier[];
}

export interface AdminUser {
  id: number;
  email: string;
  role: UserRole;
  created_at: string;
}

export interface AdminVendor {
  id: number;
  name: string;
  tax_id: string | null;
  po_count: number;
  invoice_count: number;
  created_at: string;
}

export interface AdminPO {
  id: number;
  po_number: string;
  vendor_id: number;
  vendor_name: string;
  order_date: string;
  currency: string;
  total_amount: string;
  line_count: number;
}

export interface AdminAuditEntry {
  id: number;
  user_id: number | null;
  user_email: string | null;
  invoice_id: number | null;
  action: string;
  old_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  created_at: string;
}

export interface POLineDetail {
  id: number;
  item_code: string | null;
  description: string;
  quantity: string;
  unit_price: string;
  line_total: string;
}

export interface PODetail {
  id: number;
  po_number: string;
  vendor_id: number;
  vendor_name: string;
  order_date: string;
  currency: string;
  total_amount: string;
  lines: POLineDetail[];
}

export interface GRNRecord {
  id: number;
  grn_number: string;
  po_id: number;
  po_number: string;
  received_date: string;
  line_count: number;
}
