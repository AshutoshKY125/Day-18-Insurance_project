import { useState } from 'react';

import { Button } from './Button.jsx';
import styles from './ConfirmButton.module.css';

/**
 * A button for an irreversible action that asks "are you sure?" inline, in the page,
 * instead of with window.confirm (which can't be styled, explained or tested well).
 */
export function ConfirmButton({
  children,
  question,
  confirmLabel = 'Yes, continue',
  cancelLabel = 'No, go back',
  onConfirm,
  busy = false,
  variant = 'danger',
}) {
  const [asking, setAsking] = useState(false);

  if (!asking) {
    return (
      <Button variant={variant} onClick={() => setAsking(true)}>
        {children}
      </Button>
    );
  }
  return (
    <div className={styles.confirm} role="group" aria-label="Confirm action">
      <p className={styles.question}>{question}</p>
      <div className={styles.actions}>
        <Button
          variant={variant}
          busy={busy}
          onClick={async () => {
            await onConfirm();
            setAsking(false);
          }}
        >
          {confirmLabel}
        </Button>
        <Button variant="secondary" disabled={busy} onClick={() => setAsking(false)}>
          {cancelLabel}
        </Button>
      </div>
    </div>
  );
}
