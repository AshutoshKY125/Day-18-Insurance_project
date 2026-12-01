import { useState } from 'react';
import { Link } from 'react-router-dom';

import { listOrders } from '../api/orders.js';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { orderTone } from '../utils/status.js';
import styles from './OrdersPage.module.css';

export function OrdersPage() {
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi((signal) => listOrders(page, { signal }), [page]);

  return (
    <>
      <PageHeader
        title="My orders and policies"
        actions={
          <Button to="/policies" variant="secondary">
            Browse policies
          </Button>
        }
      />
      {loading && !data && <Loading label="Loading your orders…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No orders yet">
          <p>
            <Link to="/policies">Find a policy</Link> or{' '}
            <Link to="/planner">work out what you need</Link> first.
          </p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className={styles.list}>
            {data.items.map((o) => (
              <li key={o.id} className={styles.item}>
                <div className={styles.main}>
                  <Link to={`/orders/${o.id}`} className={styles.name}>
                    {o.product_name}
                  </Link>
                  <p className={styles.meta}>
                    {o.order_ref} · {formatDate(o.created_at)}
                    {o.policy_number && (
                      <>
                        {' · '}Policy <span className={styles.mono}>{o.policy_number}</span>
                      </>
                    )}
                  </p>
                </div>
                <div className={styles.right}>
                  <Badge tone={orderTone(o.status)}>{o.status_label}</Badge>
                  <span className={styles.total}>{o.total_display}</span>
                </div>
              </li>
            ))}
          </ul>
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            onChange={setPage}
          />
        </>
      )}
    </>
  );
}
