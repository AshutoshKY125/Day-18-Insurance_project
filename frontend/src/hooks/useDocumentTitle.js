import { useEffect } from 'react';

/** Set the browser tab title. Screen readers announce it on navigation, so be specific. */
export function useDocumentTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} · InsureWise` : 'InsureWise';
  }, [title]);
}
