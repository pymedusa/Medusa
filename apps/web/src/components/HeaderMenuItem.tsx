import type { MouseEvent } from "react";
import { AppLink } from "./AppLink";
import { webRoot } from "../lib/api";
import type { HeaderAction, HeaderLink } from "./header-menus";

export function HeaderMenuItem({
  item,
  onAction,
  onNavigate,
}: {
  item: HeaderLink;
  onAction: (action: HeaderAction) => void;
  onNavigate: () => void;
}) {
  const click = (event: MouseEvent<HTMLAnchorElement>) => {
    if (item.action) {
      event.preventDefault();
      onAction(item.action);
    }
    event.currentTarget.closest("details")?.removeAttribute("open");
    onNavigate();
  };
  const content = (
    <>
      <i
        className={`menu-icon-${item.icon}`}
        aria-hidden="true"
        style={{
          backgroundImage: `url("${webRoot}/images/menu/16x_sprite_colored_menu_icons.png")`,
        }}
      />
      {item.label}
      {Boolean(item.badge) && <span className={`menu-badge ${item.tone ?? ""}`}>{item.badge}</span>}
    </>
  );
  return (
    <li>
      {item.native ? (
        <a
          href={`${webRoot}${item.href}`}
          target={item.target}
          rel={item.target ? "noopener noreferrer" : undefined}
          onClick={click}
        >
          {content}
        </a>
      ) : (
        <AppLink href={item.href} onClick={click}>
          {content}
        </AppLink>
      )}
    </li>
  );
}
