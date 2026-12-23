import React from "react";

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
  componentStack: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, error: null, componentStack: "" };
  }

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    const stack = info?.componentStack || "";
    this.setState({ componentStack: stack });
    console.error("[Veil ErrorBoundary]", error, stack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full w-full items-center justify-center bg-[#111113] p-6 text-white">
          <div className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#18181c] p-6 shadow-2xl">
            <h2 className="text-[16px] font-semibold text-white">UI recovered from an unexpected error</h2>
            <p className="mt-1.5 text-[13px] text-zinc-400">
              {this.state.error?.message || "Unknown render error"}
            </p>
            {(this.state.error?.stack || this.state.componentStack) ? (
              <pre className="mt-3 max-h-48 overflow-auto rounded-xl border border-white/10 bg-[#0c0c0f] p-3 font-mono text-[11px] text-zinc-300 whitespace-pre-wrap">
                {[this.state.error?.stack, this.state.componentStack].filter(Boolean).join("\n")}
              </pre>
            ) : null}
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => this.setState({ hasError: false, error: null, componentStack: "" })}
                className="rounded-lg border border-white/15 px-3.5 py-1.5 text-[12.5px] text-zinc-200 hover:bg-white/10"
              >
                Try Again
              </button>
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="rounded-lg bg-white px-4 py-1.5 text-[12.5px] font-medium text-black hover:bg-zinc-200"
              >
                Reload UI
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
