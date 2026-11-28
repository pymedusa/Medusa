import { useRouterState } from "@tanstack/react-router";
import { AppLink } from "./AppLink";
const settings = [
  ["general", "General"],
  ["backuprestore", "Backup/Restore"],
  ["search", "Search Settings"],
  ["providers", "Search Providers"],
  ["subtitles", "Subtitles Settings"],
  ["postProcessing", "Post-Processing"],
  ["notifications", "Notifications"],
  ["anime", "Anime"],
] as const;
export function SubMenu() {
  const path = useRouterState({ select: (state) => state.location.pathname });
  if (!path.includes("/config")) return null;
  return (
    <nav className="sub-menu" aria-label="Configuration sections">
      {settings.map(([section, label]) => (
        <AppLink key={section} href={`/config/${section}/`}>
          {label}
        </AppLink>
      ))}
    </nav>
  );
}
