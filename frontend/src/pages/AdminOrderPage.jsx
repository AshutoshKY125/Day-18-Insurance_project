import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import { cancelAdminOrder, downloadAdminPolicyDocument, getAdminOrder } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Alert } from '../components/Alert.jsx';
import { Badge } from '../components/Badge.jsx';
import { Card } from '../components/Card.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { OrderTimeline } from '../components/OrderTimeline.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { QuoteSummary } from '../components/QuoteSummary.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate, formatDateTime } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import { orderTone } from '../utils/status.js';
import styles from './AdminOrderPage.module.css';

/** One order as the back office sees it: buyer, money, policy, history and actions. */
export function AdminOrderPage() {
  const { orderId } = useParams();
  const order = useApi((signal) => getAdminOrder(orderId, { signal }), [orderId]);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [done, setDone] = useState(null);

  async function cancel() {
    setBusy(true);
    setActionError(null);
    try {
      const updated = await cancelAdminOrder(orderId);
      setDone(
        updated.status === 'refunded' ? 'Refund issued and policy cancelled.' : 'Order cancelled.',
      );
      order.reload();
    } catch (err) {
      setActionError(err);
    } finally {
      setBusy(false);
    }
  }

  const o = order.data;
  return (
    <>
      <PageHeader
        title={o ? `Order ${o.order_ref}` : 'Order'}
        lead={o ? `${o.product.name} · ${o.product.insurer_name}` : undefined}
        tabTitle="Admin order"
      />
      <AdminNav />
      <p>
        <Link to="/admin/orders">← All orders</Link>
      </p>
      {order.loading && !o && <Loading label="Loading order…" />}
      {order.error && <ErrorMessage error={order.error} onRetry={order.reload} />}
      {o && (
        <div className={styles.layout}>
          <div className={styles.main}>
            <Card as="section" aria-labelledby="summary-title">
              <h2 id="summary-title" className={styles.h2}>
                Summary <Badge tone={orderTone(o.status)}>{o.status_label}</Badge>
              </h2>
              <dl className={styles.facts}>
                <dt>Customer</dt>
                <dd>
                  {o.buyer_name ?? '—'} · {o.buyer_email ?? '—'} (user #{o.user_id})
                </dd>
                <dt>Proposer</dt>
                <dd>{o.proposer_name}</dd>
                <dt>Created</dt>
                <dd>{formatDateTime(o.created_at)}</dd>
                <dt>Payment</dt>
                <dd>
                  {o.payment.intent_id ? <code>{o.payment.intent_id}</code> : 'not started'} ·{' '}
                  {o.payment.attempts} attempt(s)
                </dd>
                {o.policy && (
                  <>
                    <dt>Policy</dt>
                    <dd>
                      <code>{o.policy.number}</code> · {formatDate(o.policy.cover_start)} to{' '}
                      {formatDate(o.policy.cover_end)}
                      {o.policy.free_look_until &&
                        ` · free-look until ${formatDate(o.policy.free_look_until)}`}
                    </dd>
                  </>
                )}
                {o.refunded_paise > 0 && (
                  <>
                    <dt>Refunded</dt>
                    <dd>{formatInr(o.refunded_paise)}</dd>
                  </>
                )}
              </dl>
              {o.status === 'issued' && (
                <DownloadButton
                  download={() => downloadAdminPolicyDocument(o.id)}
                  errorTitle="Could not download the policy document"
                  size="sm"
                >
                  Policy document (PDF)
                </DownloadButton>
              )}
            </Card>

            <div aria-live="polite">
              {done && <Alert tone="success">{done}</Alert>}
              <ErrorMessage error={actionError} title="Could not complete the action" />
            </div>

            {o.can_cancel && (
              <Card as="section" aria-labelledby="action-title">
                <h2 id="action-title" className={styles.h2}>
                  {o.status === 'issued' ? 'Cancel and refund' : 'Cancel order'}
                </h2>
                <p className={styles.muted}>
                  The same rules as for customers apply: unpaid orders are cancelled; issued health
                  and life policies are refunded pro rata within the free-look period. The customer
                  is e-mailed.
                </p>
                <ConfirmButton
                  question={
                    o.status === 'issued'
                      ? `Cancel policy ${o.policy?.number} and refund the customer?`
                      : 'Cancel this unpaid order?'
                  }
                  confirmLabel={o.status === 'issued' ? 'Yes, cancel and refund' : 'Yes, cancel'}
                  cancelLabel="No, keep it"
                  busy={busy}
                  onConfirm={cancel}
                >
                  {o.status === 'issued' ? 'Cancel and refund' : 'Cancel order'}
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
                caption="Premium"
              />
            </Card>
            <Card as="section" aria-labelledby="history-title">
              <h2 id="history-title" className={styles.h2}>
                History
              </h2>
              <OrderTimeline history={o.history} />
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
