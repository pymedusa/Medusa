import { flexRender } from "@tanstack/react-table";
import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import { showPath } from "./library-data";
import {
  episodeFileSize,
  overviewStatus,
  type EpisodeTableRow,
  type QualityProfile,
} from "./episode-table-features";
export function EpisodeSeasonRows({
  slug,
  season,
  rows,
  matching,
  columnCount,
  qualities,
}: {
  slug: string;
  season: number;
  rows: EpisodeTableRow[];
  matching: EpisodeTableRow[];
  columnCount: number;
  qualities?: QualityProfile;
}) {
  const title = season ? `Season ${season}` : "Specials";
  return (
    <tbody>
      <tr className="episode-season-heading" id={`season-${season}`}>
        <th colSpan={columnCount} scope="rowgroup">
          <input
            type="checkbox"
            aria-label={`Select ${title}`}
            checked={matching.length > 0 && matching.every((row) => row.getIsSelected())}
            onChange={(event) =>
              matching.forEach((row) => row.toggleSelected(event.target.checked))
            }
          />
          <span>{title}</span>
          {matching.some((row) => row.original.status !== "Unaired") && (
            <AppLink
              aria-label={`Manual search ${title}`}
              href={showPath(slug, "snatchSelection", {
                season: String(season),
                episode: "1",
                manual_search_type: "season",
              })}
            >
              <img
                src={`${webRoot}/images/manualsearch-white.png`}
                width={16}
                height={16}
                alt="Manual search"
              />
            </AppLink>
          )}
        </th>
      </tr>
      {rows.map((row) => (
        <tr
          key={row.id}
          data-episode={row.id}
          className={`episode-state-${overviewStatus(row.original, qualities).toLowerCase()}`}
        >
          {row.getVisibleCells().map((cell) => (
            <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
          ))}
        </tr>
      ))}
      <tr className="episode-season-footer">
        <td colSpan={columnCount}>
          Season contains {matching.length} episodes with total filesize:{" "}
          {episodeFileSize(
            matching.reduce((total, row) => total + (row.original.file?.size ?? 0), 0),
          )}
        </td>
      </tr>
      <tr className="episode-season-spacer" aria-hidden="true">
        <td colSpan={columnCount}>&nbsp;</td>
      </tr>
    </tbody>
  );
}
