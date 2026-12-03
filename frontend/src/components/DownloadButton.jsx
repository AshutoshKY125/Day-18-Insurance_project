import { useState } from 'react';

import { saveFile } from '../utils/download.js';
import { Button } from './Button.jsx';
import { ErrorMessage } from './ErrorMessage.jsx';

/**
 * A button that downloads a file from the API (e.g. a policy PDF) and shows its own busy
 * state and error, so pages only say WHAT to download.
 *
 * @param {{ download: () => Promise<{blob: Blob, fileName: string}>,
 *   errorTitle?: string, variant?: string, size?: string, children: React.ReactNode }} props
 */
export function DownloadButton({
  download,
  errorTitle = 'Could not download the file',
  variant = 'secondary',
  size = 'md',
  children,
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function handleClick() {
    setBusy(true);
    setError(null);
    try {
      saveFile(await download());
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant={variant} size={size} busy={busy} onClick={handleClick}>
        {children}
      </Button>
      <div aria-live="polite">
        <ErrorMessage error={error} title={errorTitle} />
      </div>
    </>
  );
}
