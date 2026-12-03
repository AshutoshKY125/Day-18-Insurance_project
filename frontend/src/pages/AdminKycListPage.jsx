import { Link, useSearchParams } from 'react-router-dom';

import { getKycStats, listKycApplications } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Badge } from '../components/Badge.jsx';
import { Card } from '../components/Card.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';
import { KYC_STATUS_LABELS, kycTone } from '../utils/status.js';
import styles from './AdminKycListPage.module.css';

const FACE_WORDS = {
  match: 'Match',
  no_match: 'No match',
  uncertain: 'Uncertain',
  unable: 'No face',
};

const COLUMNS = [
  {
    key: 'ref',
    label: 'Application',
    render: (a) => <Link to={`/admin/kyc/${a.id}`}>{a.ref}</Link>,
  },
  { key: 'full_name', label: 'Name' },
  { key: 'id_type_label', label: 'ID' },
  {
    key: 'face',
    label: 'Face',
    render: (a) => (a.face_match ? FACE_WORDS[a.face_match] : '—'),
  },
  {
    key: 'liveness',
    label: 'Gesture',
    render: (a) => (a.liveness ? (a.liveness === 'match' ? 'Matches' : 'Wrong / unclear') : '—'),
  },
  {
    key: 'risk',
    label: 'Risk',
    align: 'right',
    render: (a) => (a.risk_score == null ? '—' : <strong>{a.risk_score}</strong>),
  },
  {
    key: 'status',
    label: 'Status',
    render: (a) => <Badge tone={kycTone(a.status)}>{a.status_label}</Badge>,
  },
  { key: 'submitted_at', label: 'Submitted', render: (a) => formatDateTime(a.submitted_at) },
];

/** e-KYC queue: manual reviews first by filter, with the model's face and gesture results. */
export function AdminKycListPage() {
  const [params, setParams] = useSearchParams();
  const filters = { status: params.get('status') ?? '', page: Number(params.get('page') ?? 1) };
  const stats = useApi((signal) => getKycStats({ signal }), []);
  const { data, error, loading, reload } = useApi(
    (signal) => listKycApplications(filters, { signal }),
    [filters.status, filters.page],
  );
  const s = stats.data;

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
        title="Identity checks (e-KYC)"
        lead="Clean applications are verified automatically; objective failures are rejected. The rest wait here for a person."
        tabTitle="Admin KYC"
      />
      <AdminNav />
      {s && (
        <div className={styles.kpis}>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>Waiting for review</p>
            <p className={styles.kpiValue}>{s.manual_review}</p>
          </Card>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>Decided automatically</p>
            <p className={styles.kpiValue}>
              {s.auto_verified} verified · {s.auto_rejected} rejected
            </p>
          </Card>
          <Card className={styles.kpi}>
            <p className={styles.kpiLabel}>Average risk score</p>
            <p className={styles.kpiValue}>{s.average_risk ?? '—'}</p>
          </Card>
        </div>
      )}
      <div className={styles.filters}>
        <Field label="Status">
          {(props) => (
            <select
              {...props}
              value={filters.status}
              onChange={(event) => update({ status: event.target.value })}
            >
              <option value="">All submitted</option>
              {Object.entries(KYC_STATUS_LABELS)
                .filter(([value]) => value !== 'draft')
                .map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
            </select>
          )}
        </Field>
      </div>
      {loading && !data && <Loading label="Loading applications…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="Nothing here">
          <p>No applications match this filter.</p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <DataTable
            caption="KYC applications"
            columns={COLUMNS}
            rows={data.items}
            rowKey={(a) => a.id}
          />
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
