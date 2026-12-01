/**
 * Indian vehicle registration numbers, e.g. "MH 12 AB 1234" or the Bharat series "22 BH 1234 AA".
 * vehicle-status-service does the authoritative validation; this only tidies the input and
 * catches obvious typos before a network round trip.
 */

// Same shapes as vehicle-status-service's domain/registration.py (keep them in sync).
const STATE_SERIES = /^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$/;
const BHARAT_SERIES = /^\d{2}BH\d{4}[A-Z]{1,2}$/;

/** "mh-12 ab 1234" -> "MH12AB1234" */
export function normaliseRegistration(input) {
  return String(input ?? '')
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, '');
}

export function looksLikeRegistration(normalised) {
  return STATE_SERIES.test(normalised) || BHARAT_SERIES.test(normalised);
}
