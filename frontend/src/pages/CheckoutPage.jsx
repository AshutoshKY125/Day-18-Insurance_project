import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';

import { getProduct, quoteProduct } from '../api/catalogue.js';
import { createOrder } from '../api/orders.js';
import { Alert } from '../components/Alert.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { QuoteSummary } from '../components/QuoteSummary.jsx';
import { useAuth } from '../context/useAuth.js';
import { useApi } from '../hooks/useApi.js';
import { isMotor, quoteAgeFix } from '../utils/catalogue.js';
import { ageOn, todayIst } from '../utils/dates.js';
import { newIdempotencyKey } from '../utils/idempotency.js';
import { normaliseRegistration } from '../utils/registration.js';
import { validateProposer } from '../utils/validation.js';
import styles from './CheckoutPage.module.css';

const RELATIONSHIPS = ['spouse', 'child', 'parent', 'sibling', 'other'];

export function CheckoutPage() {
  const { slug } = useParams();
  const { state } = useLocation();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [inputs, setInputs] = useState(state?.inputs ?? null);

  const hasInputs = inputs !== null;
  const product = useApi(
    (signal) => (hasInputs ? getProduct(slug, { signal }) : Promise.resolve(null)),
    [slug, hasInputs],
  );
  // Re-price on arrival (and whenever inputs change): a quote is only valid for a while,
  // and the customer must see the price the server will actually charge.
  const quote = useApi(
    (signal) => (inputs ? quoteProduct(slug, inputs, { signal }) : Promise.resolve(null)),
    [slug, JSON.stringify(inputs)],
  );

  const [values, setValues] = useState({
    full_name: user?.full_name ?? '',
    date_of_birth: '',
    phone: user?.phone ?? '',
    nominee_name: '',
    nominee_relationship: '',
    vehicle_registration_number: '',
  });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  /*
   * ONE key per purchase attempt, kept across retries. If the network drops after the
   * server created the order, re-sending the same key returns that order instead of a
   * second one. Only a definite rejection (4xx: nothing was created) earns a new key.
   */
  const idempotencyKey = useRef(newIdempotencyKey('order'));

  useEffect(() => setError(null), [values]);

  if (!inputs) {
    return (
      <>
        <PageHeader title="Buy a policy" />
        <Alert tone="info">
          Please choose your cover and get a price first.{' '}
          <Link to={`/policies/${slug}`}>Go to the policy page</Link>.
        </Alert>
      </>
    );
  }
  if (product.loading) return <Loading label="Preparing checkout…" />;
  if (product.error) return <ErrorMessage error={product.error} onRetry={product.reload} />;

  const p = product.data;
  const needsNominee = p.category === 'term_life';
  const needsVehicle = isMotor(p.category);
  const ageFix = errors.date_of_birth ? null : quoteAgeFix(inputs, values.date_of_birth);
  const set = (name) => (e) => setValues((v) => ({ ...v, [name]: e.target.value }));

  async function handleSubmit(event) {
    event.preventDefault();
    const found = validateProposer(values, { needsNominee, needsVehicle });
    setErrors(found);
    if (Object.keys(found).length > 0 || quoteAgeFix(inputs, values.date_of_birth)) return;

    const body = {
      product_slug: slug,
      quote: inputs,
      proposer: {
        full_name: values.full_name.trim(),
        date_of_birth: values.date_of_birth,
        phone: values.phone,
      },
    };
    if (needsNominee) {
      body.nominee = {
        full_name: values.nominee_name.trim(),
        relationship: values.nominee_relationship,
      };
    }
    if (needsVehicle) body.vehicle_registration_number = values.vehicle_registration_number;

    setBusy(true);
    setError(null);
    try {
      const order = await createOrder(body, idempotencyKey.current);
      navigate(`/orders/${order.id}`, { replace: true });
    } catch (err) {
      if (!err.isAmbiguous) idempotencyKey.current = newIdempotencyKey('order');
      setError(err);
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Buy a policy" lead={`${p.name} · ${p.insurer.name}`} />
      <div className={styles.layout}>
        <Card as="section" aria-labelledby="proposer-title">
          <form onSubmit={handleSubmit} noValidate className={styles.form}>
            <h2 id="proposer-title">Policyholder details</h2>
            <p className={styles.muted}>
              The person who owns the policy
              {needsVehicle ? ' and the vehicle' : ' and is covered by it'}.
            </p>
            <div className={styles.fields}>
              <Field label="Full name (as on ID)" required error={errors.full_name}>
                {(f) => (
                  <input
                    {...f}
                    autoComplete="name"
                    value={values.full_name}
                    onChange={set('full_name')}
                  />
                )}
              </Field>
              <Field label="Date of birth" required error={errors.date_of_birth}>
                {(f) => (
                  <input
                    {...f}
                    type="date"
                    autoComplete="bday"
                    max={todayIst()}
                    min="1920-01-01"
                    value={values.date_of_birth}
                    onChange={set('date_of_birth')}
                  />
                )}
              </Field>
              <Field
                label="Mobile number"
                required
                hint="10 digits, without +91."
                error={errors.phone}
              >
                {(f) => (
                  <input
                    {...f}
                    type="tel"
                    inputMode="numeric"
                    autoComplete="tel-national"
                    maxLength={10}
                    value={values.phone}
                    onChange={set('phone')}
                  />
                )}
              </Field>
              {needsVehicle && (
                <Field
                  label="Vehicle registration number"
                  required
                  error={errors.vehicle_registration_number}
                >
                  {(f) => (
                    <input
                      {...f}
                      autoCapitalize="characters"
                      spellCheck={false}
                      maxLength={16}
                      placeholder="MH12AB1234"
                      value={values.vehicle_registration_number}
                      onChange={(e) =>
                        setValues((v) => ({
                          ...v,
                          vehicle_registration_number: normaliseRegistration(e.target.value),
                        }))
                      }
                    />
                  )}
                </Field>
              )}
            </div>

            {needsNominee && (
              <fieldset className={styles.nominee}>
                <legend>Nominee: who receives the payout</legend>
                <div className={styles.fields}>
                  <Field label="Nominee's full name" required error={errors.nominee_name}>
                    {(f) => (
                      <input {...f} value={values.nominee_name} onChange={set('nominee_name')} />
                    )}
                  </Field>
                  <Field label="Relationship to you" required error={errors.nominee_relationship}>
                    {(f) => (
                      <select
                        {...f}
                        value={values.nominee_relationship}
                        onChange={set('nominee_relationship')}
                      >
                        <option value="">Choose…</option>
                        {RELATIONSHIPS.map((r) => (
                          <option key={r} value={r}>
                            {r[0].toUpperCase() + r.slice(1)}
                          </option>
                        ))}
                      </select>
                    )}
                  </Field>
                </div>
              </fieldset>
            )}

            {ageFix && (
              <Alert tone="warning" title="Your price needs updating">
                <p>
                  {inputs.category === 'term_life'
                    ? `The price was for age ${inputs.age}, but this date of birth makes you ${ageOn(values.date_of_birth)}.`
                    : `The eldest person covered can't be younger than the policyholder (${ageOn(values.date_of_birth)}).`}{' '}
                  Insurers can refuse claims when the age is wrong, so the price must match.
                </p>
                <Button variant="secondary" size="sm" onClick={() => setInputs(ageFix)}>
                  Update my price
                </Button>
              </Alert>
            )}

            <ErrorMessage
              error={error}
              title={
                error?.isAmbiguous ? 'We could not confirm your order' : 'Could not place the order'
              }
            />
            {error?.isAmbiguous && (
              <p className={styles.muted}>
                It is safe to try again: you will not get a duplicate order.
              </p>
            )}

            <Button type="submit" busy={busy} disabled={!quote.data || Boolean(ageFix)}>
              Continue to payment
            </Button>
          </form>
        </Card>

        <Card as="aside" aria-labelledby="summary-title" className={styles.summary}>
          <h2 id="summary-title">Your policy</h2>
          <p>
            <strong>{p.name}</strong>
            <br />
            <span className={styles.muted}>{p.plan_type_label}</span>
          </p>
          {quote.loading && <Loading label="Checking the latest price…" />}
          {quote.error && (
            <ErrorMessage error={quote.error} title="Could not price this" onRetry={quote.reload} />
          )}
          {quote.data && (
            <QuoteSummary
              lines={quote.data.lines}
              gstPaise={quote.data.gst_paise}
              gstRateBps={quote.data.gst_rate_bps}
              totalDisplay={quote.data.total_premium_display}
            />
          )}
          <p className={styles.muted}>
            You pay on the next step. This is a demo: no real money is taken.
          </p>
        </Card>
      </div>
    </>
  );
}
