import { describe, expect, it } from 'vitest';

import { ageOn, formatDate, todayIst } from './dates.js';

describe('ageOn', () => {
  it('counts completed years only', () => {
    expect(ageOn('1996-12-02', '2026-12-01')).toBe(29); // birthday is tomorrow
    expect(ageOn('1996-12-01', '2026-12-01')).toBe(30); // birthday is today
  });

  it('handles 29 February birthdays', () => {
    expect(ageOn('2000-02-29', '2026-02-28')).toBe(25);
    expect(ageOn('2000-02-29', '2026-03-01')).toBe(26);
  });
});

describe('todayIst', () => {
  it('uses the Indian date, not the computer clock zone', () => {
    // 20:00 UTC on 1 Dec is already 01:30 on 2 Dec in India.
    expect(todayIst(new Date('2026-12-01T20:00:00Z'))).toBe('2026-12-02');
  });
});

describe('formatDate', () => {
  it('never shifts a calendar date to another day', () => {
    expect(formatDate('2027-02-28')).toBe('28 Feb 2027');
  });

  it('copes with missing values', () => {
    expect(formatDate(null)).toBe('—');
  });
});
