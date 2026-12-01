import { useState } from 'react';

import { confirmPayment, listPaymentMethods } from '../api/orders.js';
import { useApi } from '../hooks/useApi.js';
import { Alert } from './Alert.jsx';
import { Button } from './Button.jsx';
import { ErrorMessage } from './ErrorMessage.jsx';
import { Loading } from './Loading.jsx';
import styles from './PaymentPanel.module.css';

/**
 * The mock payment step. payment-service accepts only NAMED TEST METHODS, never card
 * numbers, so there is deliberately no card form here (see ADR 0012).
 *
 * @param {{ intentId: string, amountDisplay: string, onSubmitted: () => void }} props
 *   onSubmitted runs after payment-service answered; the ORDER changes a moment later,
 *   when payment-service's signed webhook reaches order-service.
 */
export function PaymentPanel({ intentId, amountDisplay, onSubmitted }) {
  const methods = useApi((signal) => listPaymentMethods({ signal }), []);
  const [method, setMethod] = useState('upi_test_success');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [declined, setDeclined] = useState(null);

  async function pay(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setDeclined(null);
    try {
      const intent = await confirmPayment(intentId, method);
      if (intent.status === 'failed') setDeclined(intent.failure_code);
      onSubmitted(intent);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={pay} className={styles.panel}>
      <fieldset className={styles.methods}>
        <legend>Choose a test payment method</legend>
        {methods.loading && <Loading label="Loading payment methods…" />}
        {methods.error && <ErrorMessage error={methods.error} onRetry={methods.reload} />}
        {methods.data?.map((m) => (
          <label key={m.id} className={styles.method}>
            <input
              type="radio"
              name="payment_method"
              value={m.id}
              checked={method === m.id}
              onChange={() => setMethod(m.id)}
            />
            <span>
              <strong>{m.label}</strong>
              <span className={styles.outcome}>{describeOutcome(m.outcome)}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {declined && (
        <Alert tone="danger" title="Payment declined">
          The (simulated) bank said: {declined.replace(/_/g, ' ')}. You can try again.
        </Alert>
      )}
      <ErrorMessage error={error} title="Payment did not go through" />

      <Button type="submit" busy={busy} disabled={!methods.data}>
        Pay {amountDisplay}
      </Button>
      <p className={styles.note}>
        Simulated payment for this demo. No real money moves and no card details are ever asked for.
      </p>
    </form>
  );
}

/** payment-service says "succeeds" or "fails: card_declined"; make it readable. */
function describeOutcome(outcome) {
  if (outcome === 'succeeds') return 'Test outcome: payment succeeds';
  const code = outcome.replace(/^fails:\s*/, '').replace(/_/g, ' ');
  return `Test outcome: payment fails (${code})`;
}
