import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { getClaimStats, listAdminClaims } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import { CLAIM_STATUS_LABELS, claimTone } from '../utils/status.js';
import styles from './AdminClaimsPage.module.css';

const PAGE_SIZE = 20;

function AiCell({ claim }) {
  if (!claim.recommendation) {
    return (
      <span className={styles.muted}>{claim.ai_status === 'running' ? 'Checking…' : '—'}</span>
    );
  }
  const approve = claim.recommendation === 'approve';
  return (
    <>
      <Badge tone={approve ? 'success' : 'danger'}>{approve ? 'Approve' : 'Reject'}</Badge>{' '}
      <span className={styles.confidence}>{claim.confidence}%</span>
      {claim.ai_status !== 'completed' && <small className={styles.muted}> (rules only)</small>}
    </>
  );
}

const COLUMNS = [
  {
    key: 'claim_ref',
    label: 'Claim',
    render: (c) => <Link to={`/admin/claims/${c.id}`}>{c.claim_ref}</Link>,
  },
  {
    key: 'claimant',
    label: 'Claimant',
    render: (c) => (
      <>
        {c.claimant_name ?? `user #${c.user_id}`}
        <br />
        <small>{c.policy_number}</small>
      </>
    ),
  },
  { key: 'claim_type_label', label: 'Type' },
  { key: 'incident_date', label: 'Incident', render: (c) => formatDate(c.incident_date) },
  { key: 'ai', label: 'AI recommends', render: (c) => <AiCell claim={c} /> },
  {
    key: 'failed_checks',
    label: 'Failed checks',
    align: 'right',
    render: (c) => (c.failed_checks ? <strong>{c.failed_checks}</strong> : '0'),
  },
  {
    key: 'status',
    label: 'Status',
    render: (c) => <Badge tone={claimTone(c.status)}>{c.status_label}</Badge>,
  },
  { key: 'claimed_display', label: 'Claimed', align: 'right' },
];

/** The claims officer's queue: what the AI thinks, at a glance, newest first. */
export function AdminClaimsPage() {
  const [params, setParams] = useSearchParams();
  const filters = {
    status: params.get('status') ?? '',
    recommendation: params.get('recommendation') ?? '',
    q: params.get('q') ?? '',
    page: Number(params.get('page') ?? 1),
    page_size: PAGE_SIZE,
  };
  const [search, setSearch] = useState(filters.q);
  const stats = useApi((signal) => getClaimStats({ signal }), []);
  const { data, error, loading, reload } = useApi(
    (signal) => listAdminClaims(filters, { signal }),
    [filters.status, filters.recommendation, filters.q, filters.page],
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

  const s = stats.data;
  return (
    <>
      <PageHeader
        title="Claims"
        lead="Every submitted claim with the AI's recommendation. Open one to review and decide."
        tabTitle="Admin claims"
      />
      <AdminNav />

      {s && (
        <div className={styles.kpis}>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>Waiting for a decision</p>
            <p className={styles.kpiValue}>{s.awaiting_review}</p>
            <p className={styles.kpiHint}>{formatInr(s.claimed_awaiting_paise)} claimed</p>
          </Card>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>AI recommends</p>
            <p className={styles.kpiValue}>
              {s.ai_recommends_approve} approve · {s.ai_recommends_reject} reject
            </p>
            <p className={styles.kpiHint}>
              Average confidence {s.average_confidence == null ? '—' : `${s.average_confidence}%`}
            </p>
          </Card>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>Officer decisions</p>
            <p className={styles.kpiValue}>
              {s.officer_agreed_with_ai} agreed · {s.officer_overrode_ai} overrode
            </p>
            <p className={styles.kpiHint}>{formatInr(s.approved_paise)} approved so far</p>
          </Card>
        </div>
      )}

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
              placeholder="Claim ref, policy no., name or e-mail"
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
              {Object.entries(CLAIM_STATUS_LABELS)
                .filter(([value]) => value !== 'draft')
                .map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
            </select>
          )}
        </Field>
        <Field label="AI recommends">
          {(props) => (
            <select
              {...props}
              value={filters.recommendation}
              onChange={(event) => update({ recommendation: event.target.value })}
            >
              <option value="">Anything</option>
              <option value="approve">Approve</option>
              <option value="reject">Reject</option>
            </select>
          )}
        </Field>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      {loading && !data && <Loading label="Loading claims…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No claims match">
          <p>Clear the search or choose another filter.</p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <p className={styles.count}>{data.total} claims</p>
          <DataTable caption="Claims" columns={COLUMNS} rows={data.items} rowKey={(c) => c.id} />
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
