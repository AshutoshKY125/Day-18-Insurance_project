import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { cancelOrder, downloadPolicyDocument, getOrder, retryPayment } from '../api/orders.js';
import { Alert } from '../components/Alert.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { OrderTimeline } from '../components/OrderTimeline.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { PaymentPanel } from '../components/PaymentPanel.jsx';
import { QuoteSummary } from '../components/QuoteSummary.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import { orderTone } from '../utils/status.js';
import styles from './OrderPage.module.css';

const POLL_INTERVAL_MS = 1000;
const POLL_ATTEMPTS = 12;

export function OrderPage() {
  const { orderId } = useParams();
  const order = useApi((signal) => getOrder(orderId, { signal }), [orderId]);
  const [waiting, setWaiting] = useState(false);
  const [stillPending, setStillPending] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  /**
   * After paying, the ORDER is updated asynchronously: payment-service sends a signed
   * webhook to order-service (usually within a second, retried from its outbox if not).
   * So we poll the order briefly until it leaves "pending_payment".
   */
  async function waitForOutcome() {
    setWaiting(true);
    setStillPending(false);
    for (let attempt = 0; attempt < POLL_ATTEMPTS && alive.current; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS));
      try {
        const latest = await getOrder(orderId);
        if (!alive.current) return;
        if (latest.status !== 'pending_payment') {
          order.setData(latest);
          setWaiting(false);
          return;
        }
      } catch {
        // a blip while polling: just try again on the next tick
      }
    }
    if (alive.current) {
      setWaiting(false);
      setStillPending(true);
    }
  }

  async function runAction(action) {
    setActionBusy(true);
    setActionError(null);
    try {
      order.setData(await action(orderId));
    } catch (err) {
      setActionError(err);
    } finally {
      setActionBusy(false);
    }
  }

  if (order.loading && !order.data) return <Loading label="Loading order…" />;
  if (order.error) {
    return (
      <>
        <PageHeader title="Order" />
        <ErrorMessage
          error={order.error}
          onRetry={order.error.status === 404 ? null : order.reload}
        />
        <p>
          <Link to="/orders">← My orders</Link>
        </p>
      </>
    );
  }

  const o = order.data;
  const canPay = o.status === 'pending_payment' && o.payment.intent_id;
  const needsNewIntent =
    o.can_retry_payment && (o.status === 'payment_failed' || !o.payment.intent_id);

  return (
    <>
      <p className={styles.back}>
        <Link to="/orders">← My orders</Link>
      </p>
      <PageHeader
        title={o.product.name}
        tabTitle={`Order ${o.order_ref}`}
        lead={`Order ${o.order_ref} · ${o.product.insurer_name}`}
      />

      <div className={styles.layout}>
        <div className={styles.main}>
          <Card as="section" aria-labelledby="status-title">
            <h2 id="status-title" className={styles.statusTitle}>
              Status: <Badge tone={orderTone(o.status)}>{o.status_label}</Badge>
            </h2>
            <p>{o.next_action}</p>

            {o.policy && (
              <dl className={styles.policy}>
                <dt>Policy number</dt>
                <dd className={styles.policyNumber}>{o.policy.number}</dd>
                <dt>Cover</dt>
                <dd>
                  {formatDate(o.policy.cover_start)} to {formatDate(o.policy.cover_end)}
                </dd>
                {o.policy.free_look_until && (
                  <>
                    <dt>Free-look until</dt>
                    <dd>
                      {formatDate(o.policy.free_look_until)}: change your mind by then for a refund
                    </dd>
                  </>
                )}
              </dl>
            )}
            {o.refunded_paise > 0 && (
              <Alert tone="info">{formatInr(o.refunded_paise)} has been refunded.</Alert>
            )}

            <div aria-live="polite">
              {waiting && <Loading label="Payment sent. Waiting for the insurer to confirm…" />}
              {stillPending && (
                <Alert tone="warning" title="Still confirming">
                  <p>
                    Your payment is being processed. This can take a little longer when a service is
                    busy; nothing is lost.
                  </p>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setStillPending(false);
                      order.reload();
                    }}
                  >
                    Check again
                  </Button>
                </Alert>
              )}
              {o.status === 'issued' && !waiting && (
                <Alert tone="success" title="You're covered">
                  <p>
                    Your confirmation and receipt are in your <Link to="/inbox">inbox</Link>.
                  </p>
                  <DownloadButton
                    download={() => downloadPolicyDocument(o.id)}
                    errorTitle="Could not download the policy document"
                    size="sm"
                  >
                    Download policy document (PDF)
                  </DownloadButton>
                </Alert>
              )}
            </div>
          </Card>

          {canPay && !waiting && (
            <Card as="section" aria-labelledby="pay-title">
              <h2 id="pay-title">Pay for your policy</h2>
              <PaymentPanel
                intentId={o.payment.intent_id}
                amountDisplay={o.price.total_display}
                onSubmitted={waitForOutcome}
              />
            </Card>
          )}

          {needsNewIntent && !waiting && (
            <Card as="section" aria-labelledby="retry-title">
              <h2 id="retry-title">
                {o.status === 'payment_failed' ? 'Try the payment again' : 'Start the payment'}
              </h2>
              <p>
                {o.status === 'payment_failed'
                  ? 'The last payment did not go through. Nothing was charged.'
                  : 'We could not start the payment earlier. You can start it now.'}
              </p>
              <Button busy={actionBusy} onClick={() => runAction(retryPayment)}>
                {o.status === 'payment_failed' ? 'Try again' : 'Start payment'}
              </Button>
            </Card>
          )}

          <ErrorMessage error={actionError} />

          {o.can_cancel && !waiting && (
            <Card as="section" aria-labelledby="cancel-title">
              <h2 id="cancel-title">
                {o.status === 'issued' ? 'Changed your mind?' : 'Cancel order'}
              </h2>
              <ConfirmButton
                question={
                  o.status === 'issued'
                    ? 'Cancel this policy? You will be refunded the premium minus a small charge for the days you were already covered. Your cover ends immediately.'
                    : 'Cancel this order? Nothing has been charged.'
                }
                confirmLabel={o.status === 'issued' ? 'Yes, cancel and refund' : 'Yes, cancel'}
                cancelLabel="No, keep it"
                busy={actionBusy}
                onConfirm={() => runAction(cancelOrder)}
              >
                {o.status === 'issued' ? 'Cancel for a refund' : 'Cancel order'}
              </ConfirmButton>
            </Card>
          )}
        </div>

        <div className={styles.side}>
          <Card as="section" aria-labelledby="price-title">
            <h2 id="price-title" className="visually-hidden">
              Price
            </h2>
            <QuoteSummary
              lines={o.price.lines}
              gstPaise={o.price.gst_paise}
              totalDisplay={o.price.total_display}
              caption="What you pay"
            />
          </Card>
          <Card as="section" aria-labelledby="history-title">
            <h2 id="history-title">History</h2>
            <OrderTimeline history={o.history} />
          </Card>
        </div>
      </div>
    </>
  );
}
