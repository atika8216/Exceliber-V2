import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertTriangle, RefreshCw } from 'lucide-react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[ErrorBoundary]', error, info.componentStack);
  }

  handleReset = () => {
    this.setState({ hasError: false, error: null });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          className="flex flex-col items-center justify-center min-h-[60vh] gap-6 text-center px-6 py-16"
          style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}
        >
          <AlertTriangle className="w-12 h-12 shrink-0" strokeWidth={1.5} aria-hidden />
          <div>
            <h2 className="text-lg font-semibold mb-1">Something went wrong</h2>
            <p className="text-sm max-w-md opacity-90">
              An unexpected error occurred. You can try reloading this section or refreshing the page.
            </p>
          </div>
          {this.state.error && (
            <pre className="max-w-lg w-full text-xs whitespace-pre-wrap font-mono text-left px-2 py-2 rounded-lg overflow-x-auto opacity-95">
              {this.state.error.message}
            </pre>
          )}
          <div className="flex flex-wrap gap-3 justify-center">
            <button
              type="button"
              onClick={this.handleReset}
              className="flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium transition-opacity hover:opacity-90"
              style={{ backgroundColor: 'var(--color-primary)', color: 'var(--color-surface-lowest)' }}
            >
              <RefreshCw className="w-4 h-4" />
              Try Again
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="px-5 py-2.5 rounded-xl text-sm font-medium transition-opacity hover:opacity-80"
              style={{ color: 'var(--color-danger)' }}
            >
              Reload Page
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
