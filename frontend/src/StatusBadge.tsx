import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  PauseCircle,
  Upload,
  XCircle,
} from 'lucide-react';
import type { InvoiceStatus } from './types';

const LABELS: Record<InvoiceStatus, string> = {
  uploaded: 'Uploaded',
  processing: 'Processing',
  needs_review: 'Needs Review',
  approved: 'Approved',
  rejected: 'Rejected',
  on_hold: 'On Hold',
  failed: 'Failed',
};

export function StatusBadge({ status }: { status: InvoiceStatus }) {
  const icon = (() => {
    switch (status) {
      case 'uploaded':
        return <Upload size={12} />;
      case 'processing':
        return <Loader2 size={12} className="spin" />;
      case 'needs_review':
        return <AlertTriangle size={12} />;
      case 'approved':
        return <CheckCircle2 size={12} />;
      case 'rejected':
        return <XCircle size={12} />;
      case 'on_hold':
        return <PauseCircle size={12} />;
      case 'failed':
        return <Clock size={12} />;
    }
  })();

  return (
    <span className={`badge badge-${status}`}>
      {icon}
      {LABELS[status]}
    </span>
  );
}
