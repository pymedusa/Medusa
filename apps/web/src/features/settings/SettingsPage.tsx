import { AppLink } from "../../components/AppLink";
import { SystemInformation } from "./SystemInformation";
import { SettingsSection } from "./SettingsSection";
import { useConfiguration } from "./useConfiguration";

const pages = [
  { section: "general", title: "General" },
  { section: "anime", title: "Anime" },
  { section: "search", title: "Search & clients" },
  { section: "providers", title: "Search providers" },
  { section: "postProcessing", title: "Post-processing" },
  { section: "subtitles", title: "Subtitles" },
  { section: "notifications", title: "Notifications" },
  { section: "backuprestore", title: "Backup & restore" },
  { section: "info", title: "System information" },
];
export function SettingsPage({ section: requestedSection }: { section: string }) {
  const section =
    pages.find((page) => page.section.toLowerCase() === requestedSection.toLowerCase())?.section ??
    "general";
  const title = pages.find((page) => page.section === section)?.title ?? "General";
  const query = useConfiguration();
  return (
    <main>
      <header className="page-heading">
        <div>
          <p className="muted">Configuration</p>
          <h1>{title}</h1>
        </div>
      </header>
      <nav className="toolbar" aria-label="Configuration pages">
        {pages.map((page) => (
          <AppLink
            className="button secondary"
            href={`/config/${page.section}`}
            key={page.section}
            aria-current={page.section === section ? "page" : undefined}
          >
            {page.title}
          </AppLink>
        ))}
      </nav>
      {section === "info" ? (
        <SystemInformation />
      ) : (
        <>
          {query.isPending && <output>Loading settings…</output>}
          {query.isError && (
            <div className="panel">
              <p className="error" role="alert">
                {query.error.message}
              </p>
              <button
                type="button"
                className="button secondary"
                onClick={() => {
                  void query.refetch();
                }}
              >
                Retry
              </button>
            </div>
          )}
          {query.data && (
            <SettingsSection section={section} title={title} configuration={query.data} />
          )}
        </>
      )}
    </main>
  );
}
