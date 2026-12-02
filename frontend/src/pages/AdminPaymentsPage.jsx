import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { listAdminPayments } from '../api/admin.js';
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
import { formatInr } from '../utils/money.js';
import styles from './AdminPaymentsPage.module.css';

const PAGE_SIZE = 20;

/** Payment intent statuses (payment-service) with a label and a badge tone. */
const PAYMENT_STATUSES = {
  requires_payment: ['Waiting for payment', 'warning'],
  succeeded: ['Paid', 'success'],
  failed: ['Failed', 'danger'],
  canceled: ['Cancelled', 'neutral'],
  partially_refunded: ['Partly refunded', 'info'],
  refunded: ['Refunded', 'info'],
};

const COLUMNS = [
  { key: 'id', label: 'Payment', render: (p) => <code>{p.id}</code> },
  { key: 'created_at', label: 'Created', render: (p) => formatDateTime(p.created_at) },
  {
    key: 'customer_name',
    label: 'Customer',
    render: (p) => p.customer_name ?? `#${p.customer_id}`,
  },
  { key: 'description', label: 'For' },
  { key: 'payment_method', label: 'Method', render: (p) => p.payment_method ?? '—' },
  {
    key: 'status',
    label: 'Status',
    render: (p) => {
      const [label, tone] = PAYMENT_STATUSES[p.status] ?? [p.status, 'neutral'];
      return <Badge tone={tone}>{label}</Badge>;
    },
  },
  {
    key: 'amount',
    label: 'Amount',
    align: 'right',
    render: (p) => formatInr(p.amount_paise),
  },
  {
    key: 'refunded',
    label: 'Refunded',
    align: 'right',
    render: (p) => (p.refunded_paise ? formatInr(p.refunded_paise) : '—'),
  },
];

/** Every payment attempt across all customers (the mock gateway's ledger). */
export function AdminPaymentsPage() {
  const [params, setParams] = useSearchParams();
  const filters = {
    status: params.get('status') ?? '',
    q: params.get('q') ?? '',
    page: Number(params.get('page') ?? 1),
    page_size: PAGE_SIZE,
  };
  const [search, setSearch] = useState(filters.q);
  const { data, error, loading, reload } = useApi(
    (signal) => listAdminPayments(filters, { signal }),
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
        title="Payments"
        lead="Every payment attempt and refund (simulated gateway)."
        tabTitle="Admin payments"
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
              placeholder="Payment id, customer or policy"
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
              {Object.entries(PAYMENT_STATUSES).map(([value, [label]]) => (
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

      {loading && !data && <Loading label="Loading payments…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No payments match">
          <p>Clear the search or choose another status.</p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <p className={styles.count}>{data.total} payments</p>
          <DataTable caption="Payments" columns={COLUMNS} rows={data.items} rowKey={(p) => p.id} />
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
