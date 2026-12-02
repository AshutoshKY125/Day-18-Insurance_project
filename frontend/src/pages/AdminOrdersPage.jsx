import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { listAdminOrders } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';
import { ORDER_STATUS_LABELS, orderTone } from '../utils/status.js';
import styles from './AdminOrdersPage.module.css';

const PAGE_SIZE = 20;

const COLUMNS = [
  {
    key: 'order_ref',
    label: 'Order',
    render: (o) => <Link to={`/admin/orders/${o.id}`}>{o.order_ref || o.id.slice(0, 8)}</Link>,
  },
  { key: 'created_at', label: 'Created', render: (o) => formatDateTime(o.created_at) },
  {
    key: 'buyer',
    label: 'Customer',
    render: (o) => (
      <>
        {o.buyer_name ?? '—'}
        <br />
        <small>{o.buyer_email}</small>
      </>
    ),
  },
  { key: 'product_name', label: 'Policy' },
  {
    key: 'status',
    label: 'Status',
    render: (o) => <Badge tone={orderTone(o.status)}>{o.status_label}</Badge>,
  },
  { key: 'total_display', label: 'Premium', align: 'right' },
];

/** Every customer's orders, with search and a status filter kept in the URL. */
export function AdminOrdersPage() {
  const [params, setParams] = useSearchParams();
  const filters = {
    status: params.get('status') ?? '',
    q: params.get('q') ?? '',
    page: Number(params.get('page') ?? 1),
    page_size: PAGE_SIZE,
  };
  const [search, setSearch] = useState(filters.q);
  const { data, error, loading, reload } = useApi(
    (signal) => listAdminOrders(filters, { signal }),
    [filters.status, filters.q, filters.page],
  );

  function update(changes) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === '' || value == null) next.delete(key);
      else next.set(key, String(value));
    }
    if (!('page' in changes)) next.delete('page');
    setParams(next);
  }

  return (
    <>
      <PageHeader
        title="Orders"
        lead="All customers' orders, newest first."
        tabTitle="Admin orders"
      />
      <AdminNav />
      <form
        className={styles.filters}
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          update({ q: search.trim() });
        }}
      >
        <Field label="Search" className={styles.grow}>
          {(props) => (
            <input
              {...props}
              type="search"
              value={search}
              maxLength={100}
              placeholder="Order ref, policy no., name, e-mail or policy"
              onChange={(event) => setSearch(event.target.value)}
            />
          )}
        </Field>
        <Field label="Status">
          {(props) => (
            <select
              {...props}
              value={filters.status}
              onChange={(event) => update({ status: event.target.value })}
            >
              <option value="">All statuses</option>
              {Object.entries(ORDER_STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      {loading && !data && <Loading label="Loading orders…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No orders match">
          <p>Clear the search or choose another status.</p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <p className={styles.count}>{data.total} orders</p>
          <DataTable caption="Orders" columns={COLUMNS} rows={data.items} rowKey={(o) => o.id} />
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            onChange={(page) => update({ page })}
          />
        </>
      )}
    </>
  );
}
