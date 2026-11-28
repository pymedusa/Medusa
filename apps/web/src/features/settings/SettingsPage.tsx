import { Link, useRouterState } from "@tanstack/react-router";
import { SystemInformation } from "./SystemInformation";
import { SettingsSection } from "./SettingsSection";
import { useConfiguration } from "./useConfiguration";
import { settingsTabs, settingsTitles } from "./settings-tabs";
import { useSettingsTab } from "./useSettingsTab";
import "./settings.css";

export function SettingsPage({ section: requestedSection }: { section: string }) {
  const section =
    Object.keys(settingsTitles).find(
      (value) => value.toLowerCase() === requestedSection.toLowerCase(),
    ) ?? "info";
  const title = settingsTitles[section] ?? "Medusa Configuration";
  const tabs = settingsTabs[section] ?? [];
  const activeTab = useSettingsTab(tabs);
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const query = useConfiguration();
  return (
    <section aria-labelledby="config-title" id="config" className="medusa-settings">
      <h1 id="config-title" className="page-title">
        {title}
      </h1>
      <div id="config-content">
        {tabs.length > 0 && (
          <nav className="config-tabs" aria-label={`${title} sections`}>
            {tabs.map((tab) => (
              <Link
                key={tab.id}
                to={pathname}
                activeOptions={{ exact: true, includeHash: true }}
                hash={tab.id}
                search={(previous: Record<string, unknown>) => previous}
                resetScroll={false}
                hashScrollIntoView={false}
                aria-current={activeTab === tab.id ? "page" : undefined}
              >
                {tab.title}
              </Link>
            ))}
          </nav>
        )}
        {section === "info" ? (
          <SystemInformation />
        ) : (
          <>
            {query.isPending && <output>Loading settings…</output>}
            {query.isError && (
              <div>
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
            {query.data &&
              tabs.map((tab) => (
                <div key={`${section}-${tab.id}`} hidden={activeTab !== tab.id}>
                  <SettingsSection
                    section={section}
                    tab={tab.id}
                    title={title}
                    configuration={query.data}
                  />
                </div>
              ))}
          </>
        )}
      </div>
    </section>
  );
}
