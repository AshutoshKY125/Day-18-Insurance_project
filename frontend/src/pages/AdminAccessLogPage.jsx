import { getAccessLog } from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Badge } from '../components/Badge.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';

const statusTone = (status) => (status < 300 ? 'success' : status < 500 ? 'warning' : 'danger');

const COLUMNS = [
  { key: 'at', label: 'When', render: (e) => formatDateTime(e.at) },
  { key: 'admin_id', label: 'Admin', render: (e) => `#${e.admin_id}` },
  { key: 'method', label: 'Action', render: (e) => <code>{e.method}</code> },
  {
    key: 'path',
    label: 'What',
    render: (e) => (
      <code>
        {e.path.replace('/api/v1', '')}
        {e.query ? `?${e.query}` : ''}
      </code>
    ),
  },
  {
    key: 'status',
    label: 'Result',
    render: (e) => <Badge tone={statusTone(e.status)}>{e.status}</Badge>,
  },
  { key: 'reason', label: 'Reason given', render: (e) => e.reason ?? '—' },
];

/** Guardrail: every admin request, recorded by the gateway. Read-only, newest first. */
export function AdminAccessLogPage() {
  const { data, error, loading, reload } = useApi((signal) => getAccessLog(200, { signal }), []);
  return (
    <>
      <PageHeader
        title="Admin access log"
        lead="Every request an administrator makes to customer data: who, what, when, the result and, for personal data, the reason. Append-only; viewing this page is logged too."
        tabTitle="Access log"
      />
      <AdminNav />
      {loading && !data && <Loading label="Loading the access log…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="Nothing logged yet">
          <p>Admin requests appear here as they happen.</p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <DataTable
          caption="Admin access log"
          columns={COLUMNS}
          rows={data.items}
          rowKey={(e) => `${e.at}-${e.request_id}`}
        />
      )}
    </>
  );
}
