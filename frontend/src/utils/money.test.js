import { describe, expect, it } from 'vitest';

import { formatInr, formatLakhCrore, paiseToRupeesInput, rupeesToPaise } from './money.js';

describe('rupeesToPaise', () => {
  it.each([
    ['1', 100],
    ['12,50,000', 125_000_000],
    ['₹ 18,00,000', 180_000_000],
    ['1.5', 150],
    ['1.05', 105],
    ['1.005', null], // more than 2 decimals is not money
    ['0', 0],
  ])('%s -> %s', (input, expected) => {
    expect(rupeesToPaise(input)).toBe(expected);
  });

  it('is exact where floating point is not', () => {
    // The classic trap: 1.15 * 100 === 114.99999999999999 in JavaScript.
    expect(1.15 * 100).not.toBe(115);
    expect(rupeesToPaise('1.15')).toBe(115);
  });

  it.each(['', 'abc', '-5', '1.2.3', '12e3', null])('rejects %s', (input) => {
    expect(rupeesToPaise(input)).toBeNull();
  });
});

describe('formatting', () => {
  it('uses Indian lakh/crore grouping', () => {
    expect(formatInr(123_456_789)).toBe('₹12,34,567.89');
    expect(formatInr(2_000_000, { whole: true })).toBe('₹20,000');
  });

  it('shows big round amounts in lakh and crore', () => {
    expect(formatLakhCrore(50 * 100_000 * 100)).toBe('₹50 lakh');
    expect(formatLakhCrore(150 * 100_000 * 100)).toBe('₹1.5 crore');
  });

  it('round-trips paise back to an input string', () => {
    expect(paiseToRupeesInput(125_000_050)).toBe('1250000.50');
    expect(paiseToRupeesInput(500_000)).toBe('5000');
    expect(rupeesToPaise(paiseToRupeesInput(125_000_050))).toBe(125_000_050);
  });
});
