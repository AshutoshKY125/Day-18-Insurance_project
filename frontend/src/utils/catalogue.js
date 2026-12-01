/** Catalogue vocabulary and quote helpers shared by the product, compare and checkout pages. */

import { ageOn } from './dates.js';
import { PAISE_PER_LAKH } from './money.js';

export const CATEGORY_ORDER = ['health', 'motor_car', 'motor_bike', 'term_life'];

export const ADDON_LABELS = {
  zero_depreciation: 'Zero depreciation (full value of replaced parts)',
  engine_protection: 'Engine protection (water/oil damage to engine)',
  consumables: 'Consumables (nuts, bolts, oil, coolant)',
  roadside_assistance: '24x7 roadside assistance',
};

export const NCB_OPTIONS = [0, 20, 25, 35, 45, 50];

// Common "round" cover amounts in lakh; the product's min/max decide which are offered.
const COVER_STEPS_LAKH = [
  1, 2, 3, 4, 5, 7, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200, 250, 300, 500, 750, 1000, 1500,
  2000, 5000, 10000,
];

/** Cover amounts (paise) between a product's limits, always whole lakhs. */
export function coverOptions(minPaise, maxPaise) {
  return COVER_STEPS_LAKH.map((lakh) => lakh * PAISE_PER_LAKH).filter(
    (p) => p >= minPaise && p <= maxPaise,
  );
}

export const isMotor = (category) => category === 'motor_car' || category === 'motor_bike';

/** Sensible starting inputs for a product's quote form, inside its limits. */
export function defaultQuoteInputs(product) {
  const hints = product.quote_hints;
  const covers = coverOptions(hints.min_cover_paise, hints.max_cover_paise);
  const middleCover = covers[Math.floor(covers.length / 2)] ?? hints.min_cover_paise;
  const age = Math.max(30, hints.min_entry_age ?? 18);

  switch (product.category) {
    case 'health':
      return {
        category: 'health',
        eldest_member_age: age,
        adults: 1,
        children: 0,
        sum_insured_paise: middleCover,
      };
    case 'term_life':
      return {
        category: 'term_life',
        age,
        cover_paise: middleCover,
        term_years: Math.min(30, (hints.max_maturity_age ?? 85) - age),
        smoker: false,
      };
    default:
      return {
        category: product.category,
        idv_paise: product.plan_type === 'third_party' ? null : 5 * PAISE_PER_LAKH,
        vehicle_age_years: 2,
        engine_cc: product.category === 'motor_bike' ? 150 : 1200,
        ncb_percent: 0,
        addons: [],
      };
  }
}

/**
 * order-service rejects a quote that disagrees with the buyer's date of birth
 * (AGE_MISMATCH). Return the corrected inputs when a fix is needed, else null.
 */
export function quoteAgeFix(inputs, dateOfBirth) {
  if (!dateOfBirth) return null;
  const age = ageOn(dateOfBirth);
  if (inputs.category === 'term_life' && inputs.age !== age) return { ...inputs, age };
  if (inputs.category === 'health' && inputs.eldest_member_age < age)
    return { ...inputs, eldest_member_age: age };
  return null;
}
