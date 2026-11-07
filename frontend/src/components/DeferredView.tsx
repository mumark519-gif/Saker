import { Component, createElement, lazy, Suspense, useState, type Attributes, type ComponentProps, type ComponentType, type ReactNode } from "react";

export class ViewLoadBoundary extends Component<{ children: ReactNode; name: string; onRetry: () => void; failureContent?: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <section role="alert" className="research-error">
      <p>{this.props.name} could not be opened. Check your connection and retry. No action has been executed by this loading screen.</p>
      <button type="button" onClick={() => { this.props.onRetry(); this.setState({ failed: false }); }}>Retry {this.props.name}</button>
      {this.props.failureContent}
    </section>;
    return this.props.children;
  }
}

// A new lazy instance on explicit retry avoids React's cached rejected import.
// The wrapper is stable across ordinary parent updates; no draft is remounted
// unless the child has already failed and the user explicitly retries.
export function deferredView<P extends object>(loader: () => Promise<{ default: ComponentType<P> }>, name: string, fallback?: (props: P) => ReactNode, failedFallback?: (props: P) => ReactNode) {
  return function DeferredView(props: P) {
    const [View, setView] = useState(() => lazy(loader));
    return <ViewLoadBoundary name={name} onRetry={() => setView(() => lazy(loader))} failureContent={failedFallback?.(props)}>
      <Suspense fallback={fallback ? fallback(props) : <p role="status" aria-live="polite">Loading {name}…</p>}>
        {createElement(View, props as Attributes & ComponentProps<typeof View>)}
      </Suspense>
    </ViewLoadBoundary>;
  };
}
