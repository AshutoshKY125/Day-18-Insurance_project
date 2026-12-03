import { useEffect, useState } from 'react';

import styles from './AuthImage.module.css';

/**
 * An image that needs the access token (identity photos are never public). It is fetched
 * through the API client, shown from a temporary object URL, and the URL is revoked when
 * the component unmounts so the photo does not linger in memory.
 *
 * @param {{ load: () => Promise<{blob: Blob}>, alt: string, className?: string }} props
 */
export function AuthImage({ load, alt, className = '' }) {
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl = null;
    let cancelled = false;
    load()
      .then(({ blob }) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // load is recreated by the parent on every render; loading once per mount is intended.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (failed) return <p className={styles.placeholder}>Image unavailable</p>;
  if (!url) return <p className={styles.placeholder}>Loading image…</p>;
  return <img src={url} alt={alt} className={`${styles.image} ${className}`} />;
}
