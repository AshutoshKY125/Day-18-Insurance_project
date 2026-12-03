import { useState } from 'react';

import { Button } from './Button.jsx';
import { ErrorMessage } from './ErrorMessage.jsx';
import { Field } from './Field.jsx';
import styles from './RevealPersonalData.module.css';

const MIN_REASON = 10;

/**
 * Guardrail for admins: personal data is masked by default. To see it, the admin writes why;
 * the reason travels in the X-Access-Reason header and the gateway's access log keeps it.
 * The revealed values live only in this component's state (gone when the page closes).
 *
 * @param {{ masked: React.ReactNode, reveal: (reason: string) => Promise<object>,
 *   render: (data: object) => React.ReactNode }} props
 */
export function RevealPersonalData({ masked, reveal, render }) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState('');
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  if (data) {
    return (
      <div className={styles.revealed}>
        {render(data)}
        <p className={styles.note}>Shown for: “{reason.trim()}” (recorded in the access log)</p>
        <Button size="sm" variant="ghost" onClick={() => setData(null)}>
          Hide again
        </Button>
      </div>
    );
  }

  async function submit(event) {
    event.preventDefault();
    if (reason.trim().length < MIN_REASON) {
      setError({ message: `Write at least ${MIN_REASON} characters.` });
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setData(await reveal(reason.trim()));
      setAsking(false);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.wrap}>
      <span className={styles.masked}>{masked}</span>
      {!asking ? (
        <Button size="sm" variant="ghost" onClick={() => setAsking(true)}>
          Reveal
        </Button>
      ) : (
        <form onSubmit={submit} className={styles.form}>
          <Field label="Why do you need to see this?" hint="Recorded in the admin access log.">
            {(props) => (
              <input
                {...props}
                value={reason}
                maxLength={200}
                onChange={(event) => setReason(event.target.value)}
              />
            )}
          </Field>
          <div className={styles.row}>
            <Button type="submit" size="sm" busy={busy}>
              Show
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </div>
          <ErrorMessage error={error} title="Not shown" />
        </form>
      )}
    </div>
  );
}
