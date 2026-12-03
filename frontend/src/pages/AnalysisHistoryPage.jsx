import { useState } from 'react';
import { Link } from 'react-router-dom';

import { deleteAnalysis, listAnalyses } from '../api/analyzer.js';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';
import styles from './AnalysisHistoryPage.module.css';

export function AnalysisHistoryPage() {
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi(
    (signal) => listAnalyses(page, { signal }),
    [page],
  );
  const [deleting, setDeleting] = useState(null);
  const [deleteError, setDeleteError] = useState(null);

  async function remove(id) {
    setDeleting(id);
    setDeleteError(null);
    try {
      await deleteAnalysis(id);
      reload();
    } catch (err) {
      setDeleteError(err);
    } finally {
      setDeleting(null);
    }
  }

  return (
    <>
      <PageHeader
        title="My policy reports"
        lead="Reports are saved when you decode a policy while logged in. Delete any you no longer need."
        actions={<Button to="/policy-decoder">Decode another policy</Button>}
      />
      <ErrorMessage error={deleteError} title="Could not delete the report" />
      {loading && !data && <Loading label="Loading your reports…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No saved reports yet">
          <p>
            <Link to="/policy-decoder">Decode a policy</Link> to see it here.
          </p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className={styles.list}>
            {data.items.map((item) => (
              <li key={item.id} className={styles.item}>
                <div className={styles.main}>
                  <Link to={`/policy-decoder/reports/${item.id}`} className={styles.name}>
                    {item.file_name}
                  </Link>
                  <p className={styles.meta}>
                    {item.policy_type} policy · {formatDateTime(item.created_at)}
                  </p>
                  <p className={styles.badges}>
                    <Badge tone="danger">{item.high_count} high risk</Badge>
                    <Badge tone="warning">{item.medium_count} watch out</Badge>
                    <Badge tone="success">{item.good_count} in your favour</Badge>
                    {item.original_kept && <Badge tone="info">PDF kept</Badge>}
                  </p>
                </div>
                <Button
                  variant="danger"
                  size="sm"
                  busy={deleting === item.id}
                  onClick={() => remove(item.id)}
                  aria-label={`Delete report ${item.file_name}`}
                >
                  Delete
                </Button>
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
