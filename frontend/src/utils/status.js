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

const SEVERITY_TONES = { high: 'danger', medium: 'warning', low: 'info', good: 'success' };

export const SEVERITY_LABELS = {
  high: 'High risk',
  medium: 'Watch out',
  low: 'Minor',
  good: 'In your favour',
};

export const vehicleTone = (status) => VEHICLE_TONES[status] ?? 'neutral';
export const orderTone = (status) => ORDER_TONES[status] ?? 'neutral';
export const severityTone = (severity) => SEVERITY_TONES[severity] ?? 'neutral';
