import { useState } from 'react';

import { ADDON_LABELS, NCB_OPTIONS, coverOptions } from '../utils/catalogue.js';
import { formatLakhCrore, paiseToRupeesInput, rupeesToPaise } from '../utils/money.js';
import { Button } from './Button.jsx';
import { Field } from './Field.jsx';
import { MoneyInput } from './MoneyInput.jsx';
import styles from './QuoteForm.module.css';

/**
 * The inputs catalogue-service needs to price ONE product. Which fields appear depends on
 * the category; the limits come from the product's `quote_hints`, so the form only offers
 * values the server will accept.
 *
 * @param {{ product: object, initial: object, onQuote: (inputs: object) => void, busy: boolean }} props
 */
export function QuoteForm({ product, initial, onQuote, busy }) {
  const hints = product.quote_hints;
  const [values, setValues] = useState(() => ({
    ...initial,
    idv_rupees: initial.idv_paise ? paiseToRupeesInput(initial.idv_paise) : '',
  }));
  const [errors, setErrors] = useState({});
  const set = (name, value) => setValues((v) => ({ ...v, [name]: value }));
  const covers = coverOptions(hints.min_cover_paise, hints.max_cover_paise);
  const needsIdv = product.plan_type !== 'third_party';

  function toggleAddon(addon) {
    setValues((v) => ({
      ...v,
      addons: v.addons.includes(addon) ? v.addons.filter((a) => a !== addon) : [...v.addons, addon],
    }));
  }

  function handleSubmit(event) {
    event.preventDefault();
    const found = {};
    const inputs = { category: product.category };

    if (product.category === 'health') {
      inputs.eldest_member_age = Number(values.eldest_member_age);
      inputs.adults = Number(values.adults);
      inputs.children = Number(values.children);
      inputs.sum_insured_paise = Number(values.sum_insured_paise);
      if (!inRange(inputs.eldest_member_age, hints.min_entry_age ?? 18, hints.max_entry_age ?? 99))
        found.eldest_member_age = `Between ${hints.min_entry_age ?? 18} and ${hints.max_entry_age ?? 99}.`;
    } else if (product.category === 'term_life') {
      inputs.age = Number(values.age);
      inputs.cover_paise = Number(values.cover_paise);
      inputs.term_years = Number(values.term_years);
      inputs.smoker = values.smoker;
      if (!inRange(inputs.age, hints.min_entry_age ?? 18, hints.max_entry_age ?? 65))
        found.age = `Between ${hints.min_entry_age ?? 18} and ${hints.max_entry_age ?? 65}.`;
      if (!inRange(inputs.term_years, 5, 50)) found.term_years = 'Between 5 and 50 years.';
      else if (hints.max_maturity_age && inputs.age + inputs.term_years > hints.max_maturity_age)
        found.term_years = `Cover must end by age ${hints.max_maturity_age}.`;
    } else {
      inputs.vehicle_age_years = Number(values.vehicle_age_years);
      inputs.engine_cc = Number(values.engine_cc);
      inputs.ncb_percent = Number(values.ncb_percent);
      inputs.addons = needsIdv ? values.addons : [];
      inputs.idv_paise = needsIdv ? rupeesToPaise(values.idv_rupees) : null;
      if (needsIdv && !inputs.idv_paise) found.idv_rupees = "Enter the vehicle's current value.";
      if (!inRange(inputs.vehicle_age_years, 0, 20)) found.vehicle_age_years = '0 to 20 years.';
      if (!inRange(inputs.engine_cc, 50, 8000)) found.engine_cc = '50 to 8000 cc.';
    }

    setErrors(found);
    if (Object.keys(found).length === 0) onQuote(inputs);
  }

  const number = (name) => ({
    inputMode: 'numeric',
    value: values[name],
    onChange: (e) => set(name, e.target.value.replace(/\D/g, '')),
  });

  return (
    <form onSubmit={handleSubmit} noValidate className={styles.form}>
      <div className={styles.fields}>
        {product.category === 'health' && (
          <>
            <Field
              label="Age of the eldest person covered"
              required
              error={errors.eldest_member_age}
            >
              {(p) => <input {...p} maxLength={2} {...number('eldest_member_age')} />}
            </Field>
            <Field label="Adults">
              {(p) => (
                <select
                  {...p}
                  value={values.adults}
                  onChange={(e) => set('adults', e.target.value)}
                >
                  {range(1, hints.max_adults ?? 2).map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Children">
              {(p) => (
                <select
                  {...p}
                  value={values.children}
                  onChange={(e) => set('children', e.target.value)}
                >
                  {range(0, hints.max_children ?? 0).map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Cover amount (sum insured)">
              {(p) => (
                <select
                  {...p}
                  value={values.sum_insured_paise}
                  onChange={(e) => set('sum_insured_paise', e.target.value)}
                >
                  {covers.map((c) => (
                    <option key={c} value={c}>
                      {formatLakhCrore(c)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </>
        )}

        {product.category === 'term_life' && (
          <>
            <Field label="Your age" required error={errors.age}>
              {(p) => <input {...p} maxLength={2} {...number('age')} />}
            </Field>
            <Field label="Payout to your family">
              {(p) => (
                <select
                  {...p}
                  value={values.cover_paise}
                  onChange={(e) => set('cover_paise', e.target.value)}
                >
                  {covers.map((c) => (
                    <option key={c} value={c}>
                      {formatLakhCrore(c)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field
              label="Years of cover"
              hint="Until your youngest dependant is independent."
              error={errors.term_years}
            >
              {(p) => <input {...p} maxLength={2} {...number('term_years')} />}
            </Field>
            <label className={styles.check}>
              <input
                type="checkbox"
                checked={values.smoker}
                onChange={(e) => set('smoker', e.target.checked)}
              />
              I smoke or use tobacco
            </label>
          </>
        )}

        {product.category !== 'health' && product.category !== 'term_life' && (
          <>
            {needsIdv && (
              <Field
                label="Vehicle's current value (IDV)"
                hint="What it would sell for today. The most the insurer pays if it is stolen."
                required
                error={errors.idv_rupees}
              >
                {(p) => (
                  <MoneyInput
                    {...p}
                    value={values.idv_rupees}
                    onChange={(v) => set('idv_rupees', v)}
                  />
                )}
              </Field>
            )}
            <Field label="Vehicle age (years)" error={errors.vehicle_age_years}>
              {(p) => <input {...p} maxLength={2} {...number('vehicle_age_years')} />}
            </Field>
            <Field label="Engine size (cc)" error={errors.engine_cc}>
              {(p) => <input {...p} maxLength={4} {...number('engine_cc')} />}
            </Field>
            <Field
              label="No-claim bonus"
              hint="Discount for claim-free years, from your last policy."
            >
              {(p) => (
                <select
                  {...p}
                  value={values.ncb_percent}
                  onChange={(e) => set('ncb_percent', e.target.value)}
                >
                  {NCB_OPTIONS.map((n) => (
                    <option key={n} value={n}>
                      {n}%
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {needsIdv && hints.available_addons.length > 0 && (
              <fieldset className={styles.addons}>
                <legend>Add-ons</legend>
                {hints.available_addons.map((addon) => (
                  <label key={addon} className={styles.check}>
                    <input
                      type="checkbox"
                      checked={values.addons.includes(addon)}
                      onChange={() => toggleAddon(addon)}
                    />
                    {ADDON_LABELS[addon] ?? addon}
                  </label>
                ))}
              </fieldset>
            )}
          </>
        )}
      </div>
      <Button type="submit" busy={busy}>
        Get my price
      </Button>
    </form>
  );
}

function inRange(n, min, max) {
  return Number.isInteger(n) && n >= min && n <= max;
}

function range(from, to) {
  return Array.from({ length: Math.max(0, to - from + 1) }, (_, i) => from + i);
}
