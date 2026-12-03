import { useParams } from 'react-router-dom';

import { downloadOriginal, getAnalysis } from '../api/analyzer.js';
import { AnalysisReport } from '../components/AnalysisReport.jsx';
import { Button } from '../components/Button.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';

/** One saved policy report, re-opened from history. */
export function AnalysisPage() {
  const { id } = useParams();
  const { data, error, loading, reload } = useApi((signal) => getAnalysis(id, { signal }), [id]);

  return (
    <>
      <PageHeader
        title="Saved policy report"
        actions={
          <>
            {data?.original_kept && (
              <DownloadButton download={() => downloadOriginal(id)}>
                Download the PDF
              </DownloadButton>
            )}
            <Button to="/policy-decoder/history" variant="secondary">
              ← All reports
            </Button>
          </>
        }
      />
      {loading && <Loading label="Loading report…" />}
      {error && <ErrorMessage error={error} onRetry={error.status === 404 ? null : reload} />}
      {data && <AnalysisReport report={data} />}
    </>
  );
}
