import { Suspense, useState } from "react";
import { Outlet, useRouterState } from "@tanstack/react-router";
import { useLiveEvents } from "../lib/use-live-events";
import { SubMenu } from "./SubMenu";
import { AppHeader } from "./AppHeader";
import { AppFooter } from "./AppFooter";
import { AppAlerts } from "./AppAlerts";
import { useConfiguration } from "../features/settings/useConfiguration";
import { getPath } from "../features/settings/configuration";
import { isShowDocument, showDocumentSlug } from "../lib/show-document";
import { FanartBackground } from "./FanartBackground";
import { PageSubmenuContext } from "./page-submenu-context";
export function AppShell() {
  const { notice, connected } = useLiveEvents();
  const configuration = useConfiguration();
  const location = useRouterState({ select: (state) => state.location });
  const wide = getPath(configuration.data, "layout.wide") === true;
  const fanartEnabled = getPath(configuration.data, "layout.fanartBackground") === true;
  const fanartOpacity = Number(
    getPath(configuration.data, "layout.fanartBackgroundOpacity") ?? 0.3,
  );
  const showPage = isShowDocument(location.pathname);
  // These are the pages that displayed backstretch in the original application.
  const randomBackgroundPage =
    /(?:^|\/)(?:home|history|schedule|errorlogs(?:\/viewlog)?|home\/status)\/?$/.test(
      location.pathname,
    );
  const backgroundSlug = showPage
    ? showDocumentSlug(location.searchStr)
    : randomBackgroundPage
      ? String(getPath(configuration.data, "main.randomShowSlug") ?? "")
      : "";
  const [submenuHost, setSubmenuHost] = useState<HTMLDivElement | null>(null);
  return (
    <PageSubmenuContext value={submenuHost}>
      <div className={`app-shell${wide ? " wide-layout" : ""}`}>
        {fanartEnabled && backgroundSlug && Number.isFinite(fanartOpacity) && (
          <FanartBackground key={backgroundSlug} slug={backgroundSlug} opacity={fanartOpacity} />
        )}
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
