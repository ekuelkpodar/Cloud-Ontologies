import { Component, type ReactNode } from "react";

/** Keeps the shell (navigation, identity) usable when a view fails to render an unexpected response shape. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { message: string | null }> {
  state = { message: null as string | null };

  static getDerivedStateFromError(error: unknown) {
    return { message: error instanceof Error ? error.message : String(error) };
  }

  render() {
    if (this.state.message === null) return this.props.children;
    return (
      <section>
        <h1>This view could not be displayed</h1>
        <div className="note note-warn" role="alert">
          <p>The page received data in a shape it could not render. Nothing was changed on the server.</p>
          <p className="mono">{this.state.message}</p>
          <button type="button" className="btn" onClick={() => this.setState({ message: null })}>Try again</button>
        </div>
      </section>
    );
  }
}
