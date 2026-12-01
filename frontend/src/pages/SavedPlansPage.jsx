import { useState } from 'react';
import { Link } from 'react-router-dom';

import { deletePlan, listPlans } from '../api/advisor.js';
import { Button } from '../components/Button.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { Pagination } from '../components/Pagination.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';
import { formatLakhCrore } from '../utils/money.js';
import styles from './SavedPlansPage.module.css';

export function SavedPlansPage() {
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi((signal) => listPlans(page, { signal }), [page]);
  const [deleting, setDeleting] = useState(null);
  const [deleteError, setDeleteError] = useState(null);

  async function remove(id) {
    setDeleting(id);
    setDeleteError(null);
    try {
      await deletePlan(id);
      reload();
    } catch (err) {
      setDeleteError(err);
    } finally {
      setDeleting(null);
    }
  }

  return (
    <>
      <PageHeader title="My cover plans" actions={<Button to="/planner">Make a new plan</Button>} />
      <ErrorMessage error={deleteError} title="Could not delete the plan" />
      {loading && !data && <Loading label="Loading your plans…" />}
      {error && <ErrorMessage error={error} onRetry={reload} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No saved plans yet">
          <p>
            <Link to="/planner">Answer a few questions</Link> while logged in to save a plan.
          </p>
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className={styles.list}>
            {data.items.map((item) => (
              <li key={item.id} className={styles.item}>
                <div className={styles.main}>
                  <Link to={`/planner/plans/${item.id}`} className={styles.headline}>
                    {item.headline}
                  </Link>
                  <p className={styles.meta}>
                    Life {formatLakhCrore(item.life_cover_paise)} · Health{' '}
                    {formatLakhCrore(item.health_cover_paise)} · {formatDateTime(item.created_at)}
                  </p>
                </div>
                <Button
                  variant="danger"
                  size="sm"
                  busy={deleting === item.id}
                  onClick={() => remove(item.id)}
                  aria-label={`Delete plan from ${formatDateTime(item.created_at)}`}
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
