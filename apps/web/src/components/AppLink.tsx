import type { AnchorHTMLAttributes } from "react";
import { Link } from "@tanstack/react-router";
export function AppLink({
  href,
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  return <Link to={href} {...props} />;
}
