import { useEffect, useRef } from "react";
import { webRoot } from "../lib/api";
import type { HeaderAction, HeaderEntry } from "./header-menus";
import { HeaderMenuItem } from "./HeaderMenuItem";
import "./menu.css";

export function HeaderMenu({
  label,
  icon,
  items,
  active = false,
  badge,
  badgeTone,
  onAction,
  onNavigate,
}: {
  label: string;
  icon?: string;
  items: HeaderEntry[];
  active?: boolean;
  badge?: number;
  badgeTone?: string;
  onAction: (action: HeaderAction) => void;
  onNavigate: () => void;
}) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const element = menu.current;
    const enter = () => {
      if (element && matchMedia("(hover: hover) and (min-width: 768px)").matches)
        element.open = true;
    };
    const leave = () => {
      if (element && matchMedia("(hover: hover) and (min-width: 768px)").matches)
        element.open = false;
    };
    element?.addEventListener("mouseenter", enter);
    element?.addEventListener("mouseleave", leave);
    return () => {
      element?.removeEventListener("mouseenter", enter);
      element?.removeEventListener("mouseleave", leave);
    };
  }, []);
  return (
    <details
      className={`header-menu${active ? " active" : ""}`}
      ref={menu}
      onToggle={(event) => {
        if (event.currentTarget.open)
          for (const other of event.currentTarget.parentElement?.querySelectorAll(
            "details[open]",
          ) ?? [])
            if (other !== event.currentTarget) other.removeAttribute("open");
      }}
    >
      <summary
        aria-label={label}
        onClick={(event) => {
          if (
            event.detail > 0 &&
            menu.current?.open &&
            matchMedia("(hover: hover) and (min-width: 768px)").matches
          )
            event.preventDefault();
        }}
      >
        {icon ? (
          <>
            <span className="mobile-menu-label">{label}</span>
            <img
              className="navbaricon"
              src={`${webRoot}/images/menu/${icon}`}
              alt=""
              aria-hidden="true"
            />
          </>
        ) : (
          label
        )}
        {Boolean(badge) && <span className={`menu-badge ${badgeTone ?? ""}`}>{badge}</span>}
        <span className="caret" />
      </summary>
      <ul>
        {items.map((item) =>
          "separator" in item ? (
            <li className="menu-divider" key={item.separator}>
              <hr />
            </li>
          ) : (
            <HeaderMenuItem
              key={item.href}
              item={item}
              onAction={onAction}
              onNavigate={onNavigate}
            />
          ),
        )}
      </ul>
    </details>
  );
}
