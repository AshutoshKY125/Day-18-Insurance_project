/**
 * Money helpers. The backend stores and sends money as integer PAISE (1 rupee = 100
 * paise); the UI shows and accepts RUPEES. These two functions are the only bridge.
 */

const PAISE_PER_RUPEE = 100;
export const PAISE_PER_LAKH = 100_000 * PAISE_PER_RUPEE;

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 2,
});

const inrWholeFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

/**
 * Format paise as Indian rupees with lakh/crore grouping: 123456789 -> "₹12,34,567.89".
 * @param {number} paise
 * @param {{ whole?: boolean }} [options] whole=true drops the paise part.
 */
export function formatInr(paise, { whole = false } = {}) {
  if (!Number.isFinite(paise)) return '—';
  return (whole ? inrWholeFormatter : inrFormatter).format(paise / PAISE_PER_RUPEE);
}

/**
 * Convert what a person typed in rupees ("12,50,000.5") into integer paise (125000050).
 *
 * Done on the STRING, not with `Number(x) * 100`, because binary floating point cannot
 * represent most decimals exactly: 1.005 * 100 === 100.49999999999999.
 *
 * @param {string|number} input
 * @returns {number|null} paise, or null when the input is not a valid non-negative amount.
 */
export function rupeesToPaise(input) {
  const text = String(input ?? '')
    .replace(/[,\s₹]/g, '')
    .trim();
  const match = /^(\d+)(?:\.(\d{0,2}))?$/.exec(text);
  if (!match) return null;
  const [, rupees, fraction = ''] = match;
  const paise = Number(rupees) * PAISE_PER_RUPEE + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(paise) ? paise : null;
}

/** Paise -> a plain rupee string for pre-filling an input: 125000050 -> "1250000.5". */
export function paiseToRupeesInput(paise) {
  if (!Number.isFinite(paise)) return '';
  const rupees = Math.trunc(paise / PAISE_PER_RUPEE);
  const rest = paise % PAISE_PER_RUPEE;
  return rest === 0 ? String(rupees) : `${rupees}.${String(rest).padStart(2, '0')}`;
}

/** Short Indian form for big round amounts: 1 crore -> "₹1 crore", 50 lakh -> "₹50 lakh". */
export function formatLakhCrore(paise) {
  const lakhs = paise / PAISE_PER_LAKH;
  if (lakhs >= 100) return `₹${trimZeros(lakhs / 100)} crore`;
  if (lakhs >= 1) return `₹${trimZeros(lakhs)} lakh`;
  return formatInr(paise, { whole: true });
}

function trimZeros(value) {
  return Number(value.toFixed(2)).toString();
}
