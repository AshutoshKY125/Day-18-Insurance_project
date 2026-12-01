import { useParams } from 'react-router-dom';

import { getPlan } from '../api/advisor.js';
import { Button } from '../components/Button.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { PlanResult } from '../components/PlanResult.jsx';
import { useApi } from '../hooks/useApi.js';

export function SavedPlanPage() {
  const { id } = useParams();
  const { data, error, loading, reload } = useApi((signal) => getPlan(id, { signal }), [id]);

  return (
    <>
      <PageHeader
        title="Saved cover plan"
        actions={
          <Button to="/planner/plans" variant="secondary">
            ← All plans
          </Button>
        }
      />
      {loading && <Loading label="Loading plan…" />}
      {error && <ErrorMessage error={error} onRetry={error.status === 404 ? null : reload} />}
      {data && <PlanResult plan={data} />}
    </>
  );
}
