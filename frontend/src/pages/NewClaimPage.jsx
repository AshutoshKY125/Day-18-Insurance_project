import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { createClaim, getClaimRequirements } from '../api/claims.js';
import { getOrder, listOrders } from '../api/orders.js';
import { Alert } from '../components/Alert.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ClaimDetailField } from '../components/ClaimDetailField.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { MoneyInput } from '../components/MoneyInput.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate, todayIst } from '../utils/dates.js';
import { rupeesToPaise } from '../utils/money.js';
import styles from './NewClaimPage.module.css';

/**
 * Step 1 of a claim: the policy, the claim type and the story with its details. Saving
 * creates a DRAFT; the next page attaches the proof documents and submits.
 */
export function NewClaimPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const requirements = useApi((signal) => getClaimRequirements({ signal }), []);
  // The newest orders are enough: customers rarely hold more than a few policies.
  const orders = useApi((signal) => listOrders(1, { signal }), []);

  const [orderId, setOrderId] = useState(params.get('order') ?? '');
  const [policy, setPolicy] = useState(null);
  const [claimType, setClaimType] = useState('');
  const [incidentDate, setIncidentDate] = useState('');
  const [amount, setAmount] = useState('');
  const [description, setDescription] = useState('');
  const [details, setDetails] = useState({});
  const [errors, setErrors] = useState({});
  const [apiError, setApiError] = useState(null);
  const [busy, setBusy] = useState(false);

  const issued = (orders.data?.items ?? []).filter((o) => o.status === 'issued');
  const types = useMemo(
    () =>
      (requirements.data?.claim_types ?? []).filter(
        (t) => policy && t.categories.includes(policy.product.category),
      ),
    [requirements.data, policy],
  );
  const spec = types.find((t) => t.type === claimType);
  const minChars = requirements.data?.min_description_chars ?? 50;

  async function choosePolicy(id) {
    setOrderId(id);
    setPolicy(null);
    setClaimType('');
    if (!id) return;
    try {
      setPolicy(await getOrder(id));
    } catch (err) {
      setApiError(err);
    }
  }

  function validate() {
    const next = {};
    if (!policy) next.order = 'Choose the policy you are claiming on.';
    if (!spec) next.type = 'Choose what kind of claim this is.';
    if (!incidentDate) next.incident = 'Enter the date it happened.';
    else if (incidentDate > todayIst()) next.incident = 'This date cannot be in the future.';
    const paise = rupeesToPaise(amount);
    if (!paise) next.amount = 'Enter the amount you are claiming, in rupees.';
    if (description.trim().length < minChars)
      next.description = `Please describe what happened in at least ${minChars} characters.`;
    for (const field of spec?.fields ?? []) {
      if (field.required && !(details[field.key] ?? '').trim())
        next[`details.${field.key}`] = `${field.label} is required.`;
    }
    return next;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const found = validate();
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    setApiError(null);
    try {
      const claim = await createClaim({
        order_id: orderId,
        claim_type: claimType,
        incident_date: incidentDate,
        claimed_amount_paise: rupeesToPaise(amount),
        description: description.trim(),
        details: Object.fromEntries(
          (spec?.fields ?? []).map((f) => [f.key, (details[f.key] ?? '').trim()]),
        ),
      });
      navigate(`/claims/${claim.id}`);
    } catch (err) {
      setApiError(err);
      const fields = typeof err.fieldErrors === 'function' ? err.fieldErrors() : {};
      if (Object.keys(fields).length) setErrors((e) => ({ ...e, ...fields }));
    } finally {
      setBusy(false);
    }
  }

  if (requirements.loading || orders.loading) return <Loading label="Loading your policies…" />;
  const loadError = requirements.error || orders.error;
  if (loadError) return <ErrorMessage error={loadError} onRetry={requirements.reload} />;

  return (
    <>
      <p className={styles.back}>
        <Link to="/claims">← My claims</Link>
      </p>
      <PageHeader
        title="Make a claim"
        lead="Tell us what happened. Next you attach your documents (PDF) and submit."
      />

      {issued.length === 0 ? (
        <Alert tone="info" title="No active policy">
          You need an active (issued) policy to claim. <Link to="/orders">See my orders</Link>.
        </Alert>
      ) : (
        <form onSubmit={handleSubmit} noValidate className={styles.form}>
          <Card as="section" aria-labelledby="policy-title">
            <h2 id="policy-title" className={styles.h2}>
              1. Policy and type of claim
            </h2>
            <Field label="Policy" error={errors.order} required>
              {(props) => (
                <select
                  {...props}
                  value={orderId}
                  onChange={(event) => choosePolicy(event.target.value)}
                >
                  <option value="">Choose a policy…</option>
                  {issued.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.product_name} · {o.policy_number}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {policy?.policy && (
              <p className={styles.cover}>
                Cover: {formatDate(policy.policy.cover_start)} to{' '}
                {formatDate(policy.policy.cover_end)} · {policy.product.insurer_name}
              </p>
            )}
            {policy && types.length === 0 && (
              <Alert tone="info">
                Claims for this kind of policy are not supported online yet.
              </Alert>
            )}
            {types.length > 0 && (
              <fieldset className={styles.types}>
                <legend>What are you claiming for?</legend>
                {errors.type && <p className={styles.error}>{errors.type}</p>}
                {types.map((t) => (
                  <label key={t.type} className={styles.typeOption}>
                    <input
                      type="radio"
                      name="claim_type"
                      value={t.type}
                      checked={claimType === t.type}
                      onChange={() => setClaimType(t.type)}
                    />
                    <span>
                      <strong>{t.label}</strong>
                      <span className={styles.muted}>{t.description}</span>
                    </span>
                  </label>
                ))}
              </fieldset>
            )}
          </Card>

          {spec && (
            <Card as="section" aria-labelledby="story-title">
              <h2 id="story-title" className={styles.h2}>
                2. What happened
              </h2>
              <div className={styles.grid}>
                <Field label="Date it happened" error={errors.incident} required>
                  {(props) => (
                    <input
                      {...props}
                      type="date"
                      max={todayIst()}
                      value={incidentDate}
                      onChange={(event) => setIncidentDate(event.target.value)}
                    />
                  )}
                </Field>
                <Field
                  label="Amount you are claiming"
                  hint="Total of the bills or the repair estimate."
                  error={errors.amount}
                  required
                >
                  {(props) => <MoneyInput {...props} value={amount} onChange={setAmount} />}
                </Field>
              </div>
              <Field
                label="Describe what happened, in your own words"
                hint={`At least ${minChars} characters. Dates, places and who was involved help a lot.`}
                error={errors.description}
                required
              >
                {(props) => (
                  <textarea
                    {...props}
                    rows={6}
                    maxLength={4000}
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                  />
                )}
              </Field>
              <p className={styles.counter} aria-live="polite">
                {description.trim().length} / {minChars} characters minimum
              </p>
              <div className={styles.grid}>
                {spec.fields.map((field) => (
                  <ClaimDetailField
                    key={field.key}
                    spec={field}
                    value={details[field.key]}
                    error={errors[`details.${field.key}`]}
                    onChange={(value) => setDetails((d) => ({ ...d, [field.key]: value }))}
                  />
                ))}
              </div>
              <h3 className={styles.h3}>Documents you will need next</h3>
              <ul className={styles.docs}>
                {spec.required_documents.map((d) => (
                  <li key={d.key}>
                    <strong>{d.label}</strong> (required): {d.hint}
                  </li>
                ))}
                {spec.optional_documents.map((d) => (
                  <li key={d.key}>
                    {d.label} (optional): {d.hint}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <ErrorMessage error={apiError} title="Could not save the claim" />
          <div className={styles.actions}>
            <Button type="submit" busy={busy} disabled={!spec}>
              Save and add documents
            </Button>
          </div>
        </form>
      )}
    </>
  );
}
