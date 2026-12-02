import { Link } from 'react-router-dom';

import { getOrderStats, getPaymentStats, getUserStats } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Badge } from '../components/Badge.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import { ORDER_STATUS_LABELS, orderTone } from '../utils/status.js';
import styles from './AdminDashboardPage.module.css';

const inr = (paise) => formatInr(paise ?? 0, { whole: true });

/** One headline number. */
function Kpi({ label, value, hint }) {
  return (
    <Card className={styles.kpi}>
      <p className={styles.kpiLabel}>{label}</p>
      <p className={styles.kpiValue}>{value}</p>
      {hint && <p className={styles.kpiHint}>{hint}</p>}
    </Card>
  );
}

/** Orders per day as bars; the numbers are also written out, so the chart is not needed. */
function Trend({ days }) {
  const peak = Math.max(1, ...days.map((d) => d.orders));
  return (
    <ol className={styles.trend}>
      {days.map((d) => (
        <li key={d.date} className={styles.day}>
          <span className={styles.barTrack} aria-hidden="true">
            <span className={styles.bar} style={{ height: `${(d.orders / peak) * 100}%` }} />
          </span>
          <span className={styles.dayCount}>{d.orders}</span>
          <span className={styles.dayLabel}>
            {formatDate(d.date).split(' ').slice(0, 2).join(' ')}
          </span>
          <span className="visually-hidden">
            {d.orders} orders, {inr(d.revenue_paise)} paid
          </span>
        </li>
      ))}
    </ol>
  );
}

export function AdminDashboardPage() {
  const users = useApi((signal) => getUserStats({ signal }), []);
  const orders = useApi((signal) => getOrderStats({ signal }), []);
  const payments = useApi((signal) => getPaymentStats({ signal }), []);
  const error = users.error || orders.error || payments.error;
  const ready = users.data && orders.data && payments.data;

  function reloadAll() {
    users.reload();
    orders.reload();
    payments.reload();
  }

  return (
    <>
      <PageHeader title="Admin dashboard" lead="Orders, money and customers at a glance." />
      <AdminNav />
      {error && <ErrorMessage error={error} onRetry={reloadAll} />}
      {!ready && !error && <Loading label="Loading dashboard…" />}
      {ready && (
        <>
          <div className={styles.kpis}>
            <Kpi
              label="Customers"
              value={users.data.customers}
              hint={`+${users.data.new_last_7_days} in the last 7 days`}
            />
            <Kpi label="Orders" value={orders.data.orders_total} />
            <Kpi label="Policies issued" value={orders.data.policies_issued} />
            <Kpi
              label="Net premium"
              value={inr(orders.data.net_revenue_paise)}
              hint={`${inr(orders.data.revenue_paise)} paid − ${inr(orders.data.refunded_paise)} refunded`}
            />
            <Kpi
              label="Payments received"
              value={inr(payments.data.captured_paise)}
              hint={`${payments.data.payments_total} payment attempts`}
            />
            <Kpi
              label="Refunds"
              value={inr(payments.data.refunded_paise)}
              hint={`${payments.data.refunds_count} refunds`}
            />
          </div>

          <div className={styles.grid}>
            <Card as="section" aria-labelledby="trend-title">
              <h2 id="trend-title" className={styles.h2}>
                Orders in the last 7 days
              </h2>
              <Trend days={orders.data.last_7_days} />
            </Card>

            <Card as="section" aria-labelledby="status-title">
              <h2 id="status-title" className={styles.h2}>
                Orders by status
              </h2>
              <ul className={styles.list}>
                {Object.entries(orders.data.by_status).map(([status, count]) => (
                  <li key={status} className={styles.row}>
                    <Link to={`/admin/orders?status=${status}`}>
                      <Badge tone={orderTone(status)}>
                        {ORDER_STATUS_LABELS[status] ?? status}
                      </Badge>
                    </Link>
                    <strong>{count}</strong>
                  </li>
                ))}
              </ul>
            </Card>

            <Card as="section" aria-labelledby="users-title">
              <h2 id="users-title" className={styles.h2}>
                Newest sign-ups
              </h2>
              <ul className={styles.list}>
                {users.data.recent.map((u) => (
                  <li key={u.id} className={styles.row}>
                    <span>
                      <strong>{u.full_name}</strong>
                      <span className={styles.muted}> {u.email}</span>
                    </span>
                    <span className={styles.muted}>{formatDate(u.created_at)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
