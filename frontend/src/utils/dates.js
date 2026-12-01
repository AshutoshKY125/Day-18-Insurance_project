/**
 * Date helpers. The backend sends instants in UTC (ISO 8601) and calendar dates as
 * "YYYY-MM-DD". We always DISPLAY in Indian time, whatever the viewer's computer is set to.
 */

const IST = 'Asia/Kolkata';

const dateFormatter = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: IST,
});

const dateTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  timeZone: IST,
});

/**
 * "2026-12-01" -> "1 Dec 2026"; an ISO instant -> its Indian calendar date.
 * A bare date is parsed as noon UTC so that no time zone can shift it to another day.
 */
export function formatDate(value) {
  if (!value) return '—';
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00Z`) : new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : dateFormatter.format(date);
}

/** ISO instant -> "1 Dec 2026, 3:45 pm" in IST. */
export function formatDateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : `${dateTimeFormatter.format(date)} IST`;
}

/** Today's calendar date in India as "YYYY-MM-DD" (the date the backend's rules use). */
export function todayIst(now = new Date()) {
  // en-CA formats as YYYY-MM-DD, which is exactly the ISO date shape.
  return new Intl.DateTimeFormat('en-CA', { timeZone: IST }).format(now);
}

/**
 * Completed years between a date of birth and a day (both "YYYY-MM-DD").
 * Mirrors order-service's `age_on`, so the age we show is the age the server checks.
 */
export function ageOn(dateOfBirth, onDay = todayIst()) {
  const [by, bm, bd] = dateOfBirth.split('-').map(Number);
  const [y, m, d] = onDay.split('-').map(Number);
  const hadBirthday = m > bm || (m === bm && d >= bd);
  return y - by - (hadBirthday ? 0 : 1);
}
