import { useCallback, useEffect, useRef, useState } from 'react';

import { isAbortError } from '../api/client.js';

/**
 * Load data when a component mounts (and again when `deps` change).
 *
 * Handles the three things every hand-written fetch-in-useEffect gets wrong:
 * 1. cancels the request when the component unmounts or deps change (AbortController);
 * 2. ignores a slow, stale response that arrives after a newer one;
 * 3. exposes loading/error/data consistently, plus `reload()` and `setData()`.
 *
 * @param {(signal: AbortSignal) => Promise<any>} loader
 * @param {any[]} deps when these change, the data is loaded again
 */
export function useApi(loader, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [version, setVersion] = useState(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    const controller = new AbortController();
    setState((s) => ({ ...s, loading: true, error: null }));
    loaderRef
      .current(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, loading: false });
      })
      .catch((error) => {
        if (controller.signal.aborted || isAbortError(error)) return;
        setState({ data: null, error, loading: false });
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- deps are supplied by the caller
  }, [...deps, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const setData = useCallback((data) => setState({ data, error: null, loading: false }), []);

  return { ...state, reload, setData };
}
