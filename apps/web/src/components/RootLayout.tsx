import { useRouterState } from "@tanstack/react-router";
import { AppShell } from "./AppShell";
import { SessionGate } from "./SessionGate";
import { LoginPage } from "../features/auth/LoginPage";
export function RootLayout() {
  const path = useRouterState({ select: (state) => state.location.pathname });
  return path.replace(/\/$/, "") === "/login" ? (
    <LoginPage />
  ) : (
    <SessionGate>
      <AppShell />
    </SessionGate>
  );
}
