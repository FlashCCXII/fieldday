// src/components/ErrorBoundary.jsx
import React from "react";
import { AlertTriangle } from "lucide-react";

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error("ErrorBoundary caught an error:", error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="rounded-card border border-negative/25 bg-negative/10 p-5">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-negative" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-content">Something went wrong</h2>
              <p className="mt-1 text-sm text-muted">
                {this.state.error?.message || "An unexpected error occurred."}
              </p>
              <button
                type="button"
                onClick={() => this.setState({ hasError: false, error: null })}
                className="mt-3 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-medium text-content transition-colors hover:border-line-strong"
              >
                Try again
              </button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

export default ErrorBoundary;
