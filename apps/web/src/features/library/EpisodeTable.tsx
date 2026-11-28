import type { RowSelectionState, Updater } from "@tanstack/react-table";
import { useEpisodeTable } from "./useEpisodeTable";
import { EpisodeTableHeader } from "./EpisodeTableHeader";
import { EpisodeSeasonRows } from "./EpisodeSeasonRows";
import { EpisodeTableControls } from "./EpisodeTableControls";
import { EpisodePagination } from "./EpisodePagination";
import type { EpisodeColumnOptions } from "./episode-columns";
import type { EpisodeTableRow, QualityProfile } from "./episode-table-features";
import type { Episode } from "./library-data";
import type { SeasonJump } from "./useSeasonJump";
import { useEpisodeSeasonJump } from "./useEpisodeSeasonJump";
export function EpisodeTable({
  data,
  options,
  selection,
  setSelection,
  specials = false,
  paginate = true,
  qualities,
  seasonJump,
}: {
  data: Episode[];
  options: EpisodeColumnOptions;
  selection: RowSelectionState;
  setSelection: (updater: Updater<RowSelectionState>) => void;
  specials?: boolean;
  paginate?: boolean;
  qualities?: QualityProfile;
  seasonJump?: SeasonJump | null;
}) {
  const { table, search, setSearch } = useEpisodeTable(
    data,
    options,
    selection,
    setSelection,
    paginate && !specials,
  );
  useEpisodeSeasonJump(table, seasonJump, paginate && !specials);
  const groups = new Map<number, EpisodeTableRow[]>();
  for (const row of table.getRowModel().rows) {
    const season = row.original.season;
    const group = groups.get(season) ?? [];
    group.push(row);
    groups.set(season, group);
  }
  const matchingGroups = new Map<number, EpisodeTableRow[]>();
  for (const row of table.getFilteredRowModel().rows) {
    const season = row.original.season;
    const group = matchingGroups.get(season) ?? [];
    group.push(row);
    matchingGroups.set(season, group);
  }
  return (
    <section className="episode-table-section" aria-label={specials ? "Specials" : "Episodes"}>
      <EpisodeTableControls
        table={table}
        search={search}
        setSearch={setSearch}
        specials={specials}
      />
      <div className="table-scroll">
        <table className="episode-table">
          <caption className="sr-only">
            {specials ? "Special episodes" : "Episodes by season"}
          </caption>
          <EpisodeTableHeader table={table} />
          {[...groups].map(([season, rows]) => (
            <EpisodeSeasonRows
              key={season}
              slug={options.slug}
              season={season}
              rows={rows}
              matching={matchingGroups.get(season) ?? []}
              columnCount={table.getVisibleLeafColumns().length}
              qualities={qualities}
            />
          ))}
        </table>
      </div>
      {!table.getRowModel().rows.length && (
        <p className="muted">No {specials ? "specials" : "episodes"} match these filters.</p>
      )}
      {paginate && !specials && <EpisodePagination table={table} />}
    </section>
  );
}
