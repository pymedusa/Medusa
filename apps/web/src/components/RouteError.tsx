import type { ErrorComponentProps } from "@tanstack/react-router";
export function RouteError({ error, reset }: ErrorComponentProps) {
  return (
    <section className="panel">
      <h1>Something went wrong</h1>
      <p role="alert" className="error">
        {error instanceof Error ? error.message : "Unexpected error"}
      </p>
      <button type="button" onClick={reset}>
        Try again
      </button>
    </section>
  );
}
