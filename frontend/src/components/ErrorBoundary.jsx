import { Component } from 'react';

import { Alert } from './Alert.jsx';

/**
 * Catches a crash while rendering one page so the header, footer and navigation keep
 * working, instead of React unmounting the whole app (a blank white screen).
 *
 * The ONE class component in this codebase: React 18 has no hook equivalent of
 * componentDidCatch / getDerivedStateFromError, so error boundaries must be classes.
 * Layout gives it key={pathname}, so navigating to another page resets it.
 */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    // In production this is where an error-tracking service would be called.
    console.error('Page crashed', error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <Alert tone="danger" title="This page hit a problem">
          <p>Something went wrong while showing this page. Your data is safe.</p>
          <p>
            <a href={window.location.pathname}>Reload the page</a> or go back to the{' '}
            <a href="/">home page</a>.
          </p>
        </Alert>
      );
    }
    return this.props.children;
  }
}
