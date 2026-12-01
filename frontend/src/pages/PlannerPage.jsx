import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { createPlan } from '../api/advisor.js';
import { Alert } from '../components/Alert.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { MoneyInput } from '../components/MoneyInput.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { PlanResult } from '../components/PlanResult.jsx';
import { useAuth } from '../context/useAuth.js';
import { INITIAL_PLANNER_FORM, toProfile, validatePlannerStep } from '../utils/plannerProfile.js';
import styles from './PlannerPage.module.css';

const STEPS = ['About you', 'Family', 'Money', 'Existing cover'];

export function PlannerPage() {
  const { status } = useAuth();
  const [step, setStep] = useState(0);
  const [form, setForm] = useState(INITIAL_PLANNER_FORM);
  const [errors, setErrors] = useState({});
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const headingRef = useRef(null);
  const resultRef = useRef(null);
  const moved = useRef(false);

  // After moving between steps, put keyboard/screen-reader focus on the new step's heading.
  useEffect(() => {
    if (moved.current) headingRef.current?.focus();
  }, [step]);

  useEffect(() => {
    if (plan) resultRef.current?.focus();
  }, [plan]);

  const set = (name, value) => setForm((f) => ({ ...f, [name]: value }));
  const text = (name) => ({ value: form[name], onChange: (e) => set(name, e.target.value) });
  const money = (name) => ({ value: form[name], onChange: (v) => set(name, v) });

  function next(event) {
    event.preventDefault();
    const found = validatePlannerStep(step, form);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    if (step < STEPS.length - 1) {
      moved.current = true;
      setStep(step + 1);
    } else {
      submit();
    }
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      setPlan(await createPlan(toProfile(form)));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  function setChildren(count) {
    setForm((f) => {
      const ages = f.children_ages.slice(0, count);
      while (ages.length < count) ages.push('');
      return { ...f, children_ages: ages };
    });
  }

  if (plan) {
    return (
      <>
        <PageHeader
          title="Your cover plan"
          tabTitle="Your cover plan"
          actions={
            <Button variant="secondary" onClick={() => setPlan(null)}>
              ← Change my answers
            </Button>
          }
        />
        <div ref={resultRef} tabIndex={-1} className={styles.result}>
          {plan.saved ? (
            <Alert tone="success">
              Saved to <Link to="/planner/plans">your plans</Link>.
            </Alert>
          ) : (
            <Alert tone="info">
              <Link to="/login">Log in</Link> before planning to keep your plans.
            </Alert>
          )}
          <PlanResult plan={plan} />
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="How much insurance do I need?"
        lead="A few questions about your life and money, then a plain-language plan. No sales calls, no jargon. Takes about 3 minutes."
        actions={
          status === 'authenticated' && (
            <Button to="/planner/plans" variant="secondary">
              My saved plans
            </Button>
          )
        }
      />

      <ol className={styles.progress} aria-label="Progress">
        {STEPS.map((name, i) => (
          <li
            key={name}
            className={i === step ? styles.current : i < step ? styles.done : ''}
            aria-current={i === step ? 'step' : undefined}
          >
            <span className={styles.stepNumber} aria-hidden="true">
              {i < step ? '✓' : i + 1}
            </span>
            {name}
          </li>
        ))}
      </ol>

      <Card>
        <form onSubmit={next} noValidate className={styles.form}>
          <h2 ref={headingRef} tabIndex={-1} className={styles.stepTitle}>
            Step {step + 1} of {STEPS.length}: {STEPS[step]}
          </h2>

          {step === 0 && (
            <div className={styles.fields}>
              <Field label="Your age" required error={errors.age}>
                {(p) => <input {...p} inputMode="numeric" maxLength={2} {...text('age')} />}
              </Field>
              <Field label="Where do you live?" hint="Hospital costs differ a lot by city.">
                {(p) => (
                  <select {...p} {...text('city_tier')}>
                    <option value="metro">Metro city (Mumbai, Delhi, Bengaluru…)</option>
                    <option value="tier2">Tier 2 city (Pune, Jaipur, Kochi…)</option>
                    <option value="tier3">Smaller town</option>
                  </select>
                )}
              </Field>
              <Check
                label="I smoke or use tobacco"
                checked={form.smoker}
                onChange={(v) => set('smoker', v)}
              />
              <Check
                label="I have a health condition (diabetes, BP, thyroid…)"
                checked={form.pre_existing_conditions}
                onChange={(v) => set('pre_existing_conditions', v)}
              />
            </div>
          )}

          {step === 1 && (
            <div className={styles.fields}>
              <Check
                label="I am married / have a partner"
                checked={form.has_spouse}
                onChange={(v) => set('has_spouse', v)}
              />
              {form.has_spouse && (
                <Field
                  label="Partner's yearly income"
                  hint="Leave empty if they don't earn."
                  error={errors.spouse_income}
                >
                  {(p) => <MoneyInput {...p} {...money('spouse_income')} />}
                </Field>
              )}
              <Field label="Children">
                {(p) => (
                  <select
                    {...p}
                    value={form.children_ages.length}
                    onChange={(e) => setChildren(Number(e.target.value))}
                  >
                    {[0, 1, 2, 3, 4, 5, 6].map((n) => (
                      <option key={n} value={n}>
                        {n === 0 ? 'None' : n}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              {form.children_ages.map((age, i) => (
                <Field key={i} label={`Age of child ${i + 1}`} error={errors[`child_${i}`]}>
                  {(p) => (
                    <input
                      {...p}
                      inputMode="numeric"
                      maxLength={2}
                      value={age}
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          children_ages: f.children_ages.map((a, j) =>
                            j === i ? e.target.value : a,
                          ),
                        }))
                      }
                    />
                  )}
                </Field>
              ))}
              <Field label="Parents who depend on you financially">
                {(p) => (
                  <select {...p} {...text('dependent_parents')}>
                    <option value="0">None</option>
                    <option value="1">One</option>
                    <option value="2">Two</option>
                  </select>
                )}
              </Field>
            </div>
          )}

          {step === 2 && (
            <div className={styles.fields}>
              <Field
                label="Your yearly income"
                hint="Your gross salary for the year, before tax."
                required
                error={errors.annual_income}
              >
                {(p) => <MoneyInput {...p} {...money('annual_income')} />}
              </Field>
              <Field label="Household spending per month" required error={errors.monthly_expenses}>
                {(p) => <MoneyInput {...p} {...money('monthly_expenses')} />}
              </Field>
              <Field label="Home loan still owed" error={errors.home_loan}>
                {(p) => <MoneyInput {...p} {...money('home_loan')} />}
              </Field>
              <Field
                label="Other loans still owed"
                hint="Car, personal, education…"
                error={errors.other_loans}
              >
                {(p) => <MoneyInput {...p} {...money('other_loans')} />}
              </Field>
              <Field
                label="Big future costs your family would still need"
                hint="E.g. children's education. Leave empty if unsure."
                error={errors.future_goals}
              >
                {(p) => <MoneyInput {...p} {...money('future_goals')} />}
              </Field>
              <Field
                label="Savings and investments"
                hint="FDs, mutual funds, stocks: money your family could use."
                error={errors.liquid_savings}
              >
                {(p) => <MoneyInput {...p} {...money('liquid_savings')} />}
              </Field>
            </div>
          )}

          {step === 3 && (
            <div className={styles.fields}>
              <Field
                label="Your own term / life cover"
                hint="Policies you bought yourself, not through work."
                error={errors.existing_life_cover}
              >
                {(p) => <MoneyInput {...p} {...money('existing_life_cover')} />}
              </Field>
              <Field
                label="Your own health cover"
                hint="Sum insured of a health policy you bought yourself."
                error={errors.existing_health_cover}
              >
                {(p) => <MoneyInput {...p} {...money('existing_health_cover')} />}
              </Field>
              <Field
                label="Health cover from your employer"
                hint="It usually ends when you change or lose your job."
                error={errors.employer_health_cover}
              >
                {(p) => <MoneyInput {...p} {...money('employer_health_cover')} />}
              </Field>
              <Check
                label="I own a car"
                checked={form.owns_car}
                onChange={(v) => set('owns_car', v)}
              />
              {form.owns_car && (
                <Field label="Car's age in years" error={errors.car_age_years}>
                  {(p) => (
                    <input {...p} inputMode="numeric" maxLength={2} {...text('car_age_years')} />
                  )}
                </Field>
              )}
              <Check
                label="I own a two-wheeler"
                checked={form.owns_bike}
                onChange={(v) => set('owns_bike', v)}
              />
              {form.owns_bike && (
                <Field label="Two-wheeler's age in years" error={errors.bike_age_years}>
                  {(p) => (
                    <input {...p} inputMode="numeric" maxLength={2} {...text('bike_age_years')} />
                  )}
                </Field>
              )}
            </div>
          )}

          {Object.keys(errors).length > 0 && (
            <Alert tone="danger">Please fix the highlighted answers.</Alert>
          )}
          <ErrorMessage error={error} title="Could not build your plan" />

          <div className={styles.nav}>
            {step > 0 && (
              <Button
                variant="secondary"
                onClick={() => {
                  setErrors({});
                  moved.current = true;
                  setStep(step - 1);
                }}
              >
                ← Back
              </Button>
            )}
            <Button type="submit" busy={busy}>
              {step < STEPS.length - 1 ? 'Next →' : 'Show my plan'}
            </Button>
          </div>
        </form>
      </Card>
    </>
  );
}

function Check({ label, checked, onChange }) {
  return (
    <label className={styles.check}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}
