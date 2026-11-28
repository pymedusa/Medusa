import { AppLink } from "./AppLink";
export function NotFoundPage() {
  return (
    <section className="panel">
      <p>404</p>
      <h1>Page not found</h1>
      <p>This page is not part of your library.</p>
      <AppLink href="/home/">Return to library</AppLink>
    </section>
  );
}
