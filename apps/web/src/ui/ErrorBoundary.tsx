import { Component, type ErrorInfo, type ReactNode } from "react";

/**
 * Keeps a crash inside the screen it happened on.
 *
 * Without this, one unexpected value anywhere in a page replaced the whole
 * application with React Router's default error screen: a raw JavaScript stack trace, with
 * the safety banner, the menu and everything the clinician had typed gone, and no way back
 * but a reload (F-003, F-026, F-031). A clinical tool must never do that.
 *
 * What survives a crash here: the shell around it (safety banner, menu, footer), the rest of
 * the page outside this boundary, and the browser history. What does not: the state inside
 * the part that crashed, which is why the message says so plainly instead of pretending.
 */

type Props = {
  children: ReactNode;
  /** What the person was doing, named in the message, e.g. "the doctor screen". */
  what: string;
  /** Extra guidance for this screen, e.g. "your typed values are still in the form". */
  note?: string;
};

type State = { error: Error | null };

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // The console is where a developer looks; the clinician gets the message below.
    console.error(
      "VirtualPatient: unhandled error in",
      this.props.what,
      error,
      info,
    );
  }

  private retry = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (error === null) return this.props.children;
    return (
      <div
        role="alert"
        data-testid="error-boundary"
        className="vp-notice vp-tone-danger space-y-3"
        data-urgency="Stopped"
      >
        <p className="font-semibold">
          Something went wrong in {this.props.what}.
        </p>
        <p>
          Nothing was sent anywhere and no result on this screen can be trusted.
          The rest of the app still works: the menu, the safety banner and your
          other screens are unaffected.
          {this.props.note ? ` ${this.props.note}` : ""}
        </p>
        <p className="text-sm">
          If it keeps happening, say what you were doing and quote this:{" "}
          {error.name}: {error.message}
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="vp-btn vp-btn-primary"
            onClick={this.retry}
          >
            Try this screen again
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={() => {
              window.location.reload();
            }}
          >
            Reload the app
          </button>
        </div>
      </div>
    );
  }
}
