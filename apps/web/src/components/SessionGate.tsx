import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { sessionToken, ApiError } from "../lib/api";
import { LoginPage } from "../features/auth/LoginPage";
export function SessionGate({ children }: { children: ReactNode }) {
  const session = useQuery({
    queryKey: ["session"],
    queryFn: sessionToken,
    retry: false,
    staleTime: 20 * 60 * 1000,
  });
  if (session.isPending)
    return (
      <main className="page">
        <output>Connecting to Medusa…</output>
      </main>
    );
  if (session.error instanceof ApiError && session.error.status === 401) return <LoginPage />;
  if (session.isError)
    return (
      <main className="page">
        <h1>Unable to connect</h1>
        <p role="alert">{session.error.message}</p>
        <button type="button" onClick={() => void session.refetch()}>
          Try again
        </button>
      </main>
    );
  return children;
}
