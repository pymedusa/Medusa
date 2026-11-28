import { useRouterState } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { webRoot } from "../lib/api";
import { useConfiguration } from "../features/settings/useConfiguration";
import { AppLink } from "./AppLink";
import { HeaderMenu } from "./HeaderMenu";
import { HeaderActionDialog } from "./HeaderActionDialog";
import {
  configMenu,
  headerBadge,
  manageMenu,
  showsMenu,
  toolsMenu,
  type HeaderConfiguration,
} from "./header-menus";
import { useHeaderActions } from "./useHeaderActions";

export function AppHeader({ connected = true }: { connected?: boolean }) {
  const [open, setOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const location = useRouterState({ select: (state) => state.location });
  const path = location.pathname;
  const activeSlug = path.includes("/displayShow")
    ? (new URLSearchParams(location.searchStr).get("showslug") ?? "")
    : "";
  const query = useConfiguration();
  const configuration = (query.data ?? {}) as HeaderConfiguration;
  const badge = headerBadge(configuration);
  const actions = useHeaderActions();
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !header.current?.contains(event.target))
        for (const menu of header.current?.querySelectorAll("details[open]") ?? [])
          menu.removeAttribute("open");
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        for (const menu of header.current?.querySelectorAll("details[open]") ?? [])
          menu.removeAttribute("open");
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  const onNavigate = () => setOpen(false);
  return (
    <header ref={header} className="app-header">
      <AppLink
        href="/home/"
        className="navbar-brand"
        title="Medusa"
        onClick={(event) => {
          if (!connected) {
            event.preventDefault();
            window.location.reload();
          }
        }}
      >
        <img src={`${webRoot}/images/medusa.png`} alt="Medusa" />
        {!connected && (
          <img className="disconnected" src={`${webRoot}/images/no16.png`} alt="Disconnected" />
        )}
      </AppLink>
      <button
        className="mobile-menu"
        type="button"
        aria-label="Toggle navigation"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {badge.count > 0 && (
          <span className={`menu-badge floating-badge ${badge.tone}`}>{badge.count}</span>
        )}
        <span className="icon-bar" />
        <span className="icon-bar" />
        <span className="icon-bar" />
      </button>
      <nav aria-label="Main navigation" className={`main-nav${open ? " is-open" : ""}`}>
        <HeaderMenu
          label="Shows"
          items={showsMenu(configuration, activeSlug)}
          active={
            (path.includes("/home") && !/\/home\/(status|update|restart|shutdown)/.test(path)) ||
            path.includes("/add")
          }
          onAction={actions.run}
          onNavigate={onNavigate}
        />
        <AppLink
          className={path.includes("/schedule") ? "active" : ""}
          href="/schedule/"
          onClick={onNavigate}
        >
          Schedule
        </AppLink>
        <AppLink
          className={path.includes("/history") ? "active" : ""}
          href="/history/"
          onClick={onNavigate}
        >
          History
        </AppLink>
        <HeaderMenu
          label="Manage"
          items={manageMenu(configuration)}
          active={path.includes("/manage")}
          onAction={actions.run}
          onNavigate={onNavigate}
        />
        <HeaderMenu
          label="Config"
          icon="system18.png"
          items={configMenu}
          active={path.includes("/config")}
          onAction={actions.run}
          onNavigate={onNavigate}
        />
        <HeaderMenu
          label="Tools"
          icon="system18-2.png"
          items={toolsMenu(configuration)}
          badge={badge.count}
          badgeTone={badge.tone}
          active={/\/(news|IRC|changes|errorlogs)(\/|$)|\/home\/(status|update|restart|shutdown)/.test(
            path,
          )}
          onAction={actions.run}
          onNavigate={onNavigate}
        />
      </nav>
      {actions.confirmation && (
        <HeaderActionDialog action={actions.confirmation} onClose={actions.dismiss} />
      )}
      {actions.notice && <output className="notice">{actions.notice}</output>}
    </header>
  );
}
