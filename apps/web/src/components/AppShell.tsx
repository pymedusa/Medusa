import { Suspense, useState } from "react";
import { Outlet } from "@tanstack/react-router";
import { useLiveEvents } from "../lib/use-live-events";
import { SubMenu } from "./SubMenu";
import { AppHeader } from "./AppHeader";
import { AppFooter } from "./AppFooter";
import { AppAlerts } from "./AppAlerts";
import { PageSubmenuContext } from "./page-submenu-context";
export function AppShell() {
  const { notice, connected } = useLiveEvents();
  const [submenuHost, setSubmenuHost] = useState<HTMLDivElement | null>(null);
  return (
    <PageSubmenuContext value={submenuHost}>
      <div className="app-shell">
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <AppHeader connected={connected} />
        <SubMenu />
        <div id="page-submenu" ref={setSubmenuHost} />
        <main id="main" className="page" tabIndex={-1}>
          <AppAlerts />
          {notice && <output className="notice">{notice}</output>}
          <Suspense fallback={<output>Loading…</output>}>
            <Outlet />
          </Suspense>
          <AppFooter />
        </main>
      </div>
    </PageSubmenuContext>
  );
}
