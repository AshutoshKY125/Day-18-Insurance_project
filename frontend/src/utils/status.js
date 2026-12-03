/**
 * Map backend status values to a badge TONE. The tone only chooses a colour; the badge
 * always also shows the backend's text label, because colour must never be the only signal.
 */

const VEHICLE_TONES = {
  active: 'success',
  expiring_soon: 'warning',
  expired: 'danger',
  not_insured: 'danger',
};

const ORDER_TONES = {
  pending_payment: 'warning',
  payment_failed: 'danger',
  issued: 'success',
  cancelled: 'neutral',
  refunded: 'info',
};

/** Labels for order-history rows (the order itself carries the server's status_label). */
export const ORDER_STATUS_LABELS = {
  pending_payment: 'Waiting for payment',
  payment_failed: 'Payment failed',
  issued: 'Policy issued',
  cancelled: 'Cancelled',
  refunded: 'Refunded',
};

const CLAIM_TONES = {
  draft: 'neutral',
  submitted: 'info',
  awaiting_review: 'warning',
  approved: 'success',
  rejected: 'danger',
};

/** Labels for claim-history rows (the claim itself carries the server's status_label). */
export const CLAIM_STATUS_LABELS = {
  draft: 'Draft',
  submitted: 'Submitted',
  awaiting_review: 'With a claims officer',
  approved: 'Approved',
  rejected: 'Rejected',
};

const SEVERITY_TONES = { high: 'danger', medium: 'warning', low: 'info', good: 'success' };

export const SEVERITY_LABELS = {
  high: 'High risk',
  medium: 'Watch out',
  low: 'Minor',
  good: 'In your favour',
};

export const vehicleTone = (status) => VEHICLE_TONES[status] ?? 'neutral';
export const orderTone = (status) => ORDER_TONES[status] ?? 'neutral';
const KYC_TONES = {
  draft: 'neutral',
  submitted: 'info',
  manual_review: 'warning',
  verified: 'success',
  rejected: 'danger',
};

export const KYC_STATUS_LABELS = {
  draft: 'Not submitted',
  submitted: 'Checking',
  manual_review: 'Manual review',
  verified: 'Verified',
  rejected: 'Rejected',
};

export const kycTone = (status) => KYC_TONES[status] ?? 'neutral';
export const claimTone = (status) => CLAIM_TONES[status] ?? 'neutral';
export const severityTone = (severity) => SEVERITY_TONES[severity] ?? 'neutral';
