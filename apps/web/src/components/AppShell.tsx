import { Suspense } from "react";
import { Outlet } from "@tanstack/react-router";
import { useLiveEvents } from "../lib/use-live-events";
import { SubMenu } from "./SubMenu";
import { AppHeader } from "./AppHeader";
import { AppFooter } from "./AppFooter";
import { AppAlerts } from "./AppAlerts";
export function AppShell() {
  const { notice, connected } = useLiveEvents();
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <AppHeader connected={connected} />
      <SubMenu />
      <main id="main" className="page" tabIndex={-1}>
        <AppAlerts />
        {notice && <output className="notice">{notice}</output>}
        <Suspense fallback={<output>Loading…</output>}>
          <Outlet />
        </Suspense>
        <AppFooter />
      </main>
    </div>
  );
}
