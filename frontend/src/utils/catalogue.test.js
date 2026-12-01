import { describe, expect, it } from 'vitest';

import { coverOptions, quoteAgeFix } from './catalogue.js';
import { todayIst } from './dates.js';

const LAKH = 100_000 * 100;

function dobForAge(age) {
  const [y, m, d] = todayIst().split('-').map(Number);
  return `${y - age}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

describe('coverOptions', () => {
  it('offers only whole-lakh amounts inside the product limits', () => {
    expect(coverOptions(5 * LAKH, 25 * LAKH)).toEqual([5, 7, 10, 15, 20, 25].map((l) => l * LAKH));
  });
});

describe('quoteAgeFix (mirrors order-service AGE_MISMATCH)', () => {
  it('term life: the quoted age must equal the age from the date of birth', () => {
    const inputs = { category: 'term_life', age: 30, cover_paise: 100 * LAKH, term_years: 30 };
    expect(quoteAgeFix(inputs, dobForAge(30))).toBeNull();
    expect(quoteAgeFix(inputs, dobForAge(32))).toEqual({ ...inputs, age: 32 });
  });

  it('health: the eldest member cannot be younger than the policyholder', () => {
    const inputs = { category: 'health', eldest_member_age: 35, adults: 2 };
    expect(quoteAgeFix(inputs, dobForAge(30))).toBeNull();
    expect(quoteAgeFix(inputs, dobForAge(40))).toEqual({ ...inputs, eldest_member_age: 40 });
  });

  it('motor: age does not matter', () => {
    expect(quoteAgeFix({ category: 'motor_car' }, dobForAge(25))).toBeNull();
  });
});
