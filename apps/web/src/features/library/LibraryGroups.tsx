import { GroupReorder } from "./GroupReorder";
import { useMemo, useState } from "react";
import type { Show } from "../../lib/types";
import type { ShowStats } from "./library-data";
import { LibraryResults } from "./LibraryResults";

export function LibraryGroups({
  shows,
  groups,
  onReorder,
  splitInTabs,
  stats,
  layout,
  posterSize,
}: {
  shows: Show[];
  groups: string[];
  onReorder: (groups: string[]) => void;
  splitInTabs: boolean;
  stats: Record<string, ShowStats>;
  layout: string;
  posterSize: number;
}) {
  const [selected, setSelected] = useState("");
  const sections = useMemo(() => {
    const membership = (show: Show) =>
      Array.isArray(show.config?.showLists)
        ? show.config.showLists.map((value: unknown) => String(value).toLowerCase())
        : [];
    const grouped = groups
      .map((title) => ({
        title,
        shows: shows.filter((show) => membership(show).includes(title.toLowerCase())),
      }))
      .filter((group) => group.shows.length);
    const uncategorized = shows.filter(
      (show) =>
        !membership(show).some((title) => groups.some((group) => group.toLowerCase() === title)),
    );
    if (uncategorized.length) grouped.push({ title: "uncategorized", shows: uncategorized });
    return grouped;
  }, [shows, groups]);
  const active = sections.some((group) => group.title === selected) ? selected : sections[0]?.title;
  return (
    <div className="show-groups">
      {splitInTabs && sections.length > 0 && (
        <div className="tabs" aria-label="Show lists">
          {sections.map((group) => (
            <button
              key={group.title}
              type="button"
              className={active === group.title ? "active" : ""}
              aria-pressed={active === group.title}
              onClick={() => setSelected(group.title)}
            >
              {group.title}
            </button>
          ))}
        </div>
      )}
      {sections
        .filter((group) => !splitInTabs || group.title === active)
        .map((group) => (
          <section key={group.title} aria-label={group.title}>
            {!splitInTabs && sections.length > 1 && (
              <div className="show-list-title">
                <GroupReorder title={group.title} groups={groups} onReorder={onReorder} />
                <h2>{group.title}</h2>
              </div>
            )}
            <LibraryResults
              shows={group.shows}
              total={group.shows.length}
              stats={stats}
              failed={false}
              loading={false}
              layout={layout}
              posterSize={posterSize}
            />
          </section>
        ))}
    </div>
  );
}
