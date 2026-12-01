import { Alert } from './Alert.jsx';
import { Button } from './Button.jsx';

/**
 * Show any error (usually an ApiError) in plain language, with what to do next.
 * Field-level validation details are listed so nothing the server said is lost, and the
 * request id is shown so a support person can find the exact log lines.
 */
export function ErrorMessage({ error, onRetry, title = 'Something went wrong' }) {
  if (!error) return null;
  const fieldErrors = typeof error.fieldErrors === 'function' ? error.fieldErrors() : {};
  const entries = Object.entries(fieldErrors);

  return (
    <Alert tone="danger" title={title}>
      <p>{error.message || 'Unexpected error.'}</p>
      {error.retryAfter != null && (
        <p>Please wait about {error.retryAfter} seconds before trying again.</p>
      )}
      {entries.length > 0 && (
        <ul>
          {entries.map(([field, message]) => (
            <li key={field}>
              <strong>{humanise(field)}</strong>: {message}
            </li>
          ))}
        </ul>
      )}
      {error.requestId && (
        <p>
          <small>Reference: {error.requestId}</small>
        </p>
      )}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </Alert>
  );
}

function humanise(field) {
  if (field === '_') return 'Request';
  const last = field.split('.').pop();
  return last.replace(/_paise$/, '').replace(/_/g, ' ');
}
