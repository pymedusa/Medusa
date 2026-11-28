import { ShowExternalLinks } from "./ShowExternalLinks";
import { ShowSummaryFilters, type SummaryFilters } from "./ShowSummaryFilters";
import { ShowFlags } from "./ShowFlags";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, webRoot } from "../../lib/api";
import { AppLink } from "../../components/AppLink";
import { ShowPoster } from "./ShowPoster";
import { ShowSummaryQualities } from "./ShowSummaryQualities";
import type { LibraryShow } from "./library-data";
import { episodeFileSize } from "./episode-table-features";

type SummaryConfiguration = {
  main?: { namingForceFolders?: boolean };
  subtitles?: { enabled?: boolean };
  search?: {
    filters?: SummaryFilters;
  };
};

export function ShowSummary({ show }: { show: LibraryShow }) {
  const [expanded, setExpanded] = useState(false);
  const configuration = useQuery({
    queryKey: ["configuration"],
    queryFn: () => api<SummaryConfiguration>("config"),
    staleTime: 30_000,
  });
  const filters = configuration.data?.search?.filters;
  const rows = summaryRows(show);
  const plot = show.plot ?? "";
  return (
    <div id="summaryBackground" className="legacy-show-details">
      <ShowPoster slug={show.id.slug} title={show.title} />
      <div className="show-info-container">
        <div className="show-summary-heading">
          <div className="show-summary-banner">
            <ShowPoster slug={show.id.slug} title={show.title} type="banner" hideWhenMissing />
          </div>
          <div className="show-metadata-badges">
            {show.rating?.imdb && (
              <span
                className="show-rating"
                aria-label={`${show.rating.imdb.rating} / 10 Stars, ${show.rating.imdb.votes} Votes`}
                title={`${show.rating.imdb.rating} / 10 Stars, ${show.rating.imdb.votes} Votes`}
                style={{ backgroundImage: `url(${webRoot}/images/rating.png)` }}
              >
                <span
                  style={{
                    width: `${Number(show.rating.imdb.rating) * 10}%`,
                    backgroundImage: `url(${webRoot}/images/rating.png)`,
                  }}
                />
              </span>
            )}
            {show.year?.start && <span>({show.year.start}) - </span>}{" "}
            {show.runtime && <span>{show.runtime} minutes - </span>}{" "}
            <ShowExternalLinks show={show} />
          </div>
          <ul className="show-genres">
            {[...new Set(show.genres)].map((genre) => (
              <li key={genre}>
                <AppLink
                  href={`https://trakt.tv/shows/popular/?genres=${encodeURIComponent(genre.toLowerCase().replaceAll(" ", "-"))}`}
                >
                  <img src={`${webRoot}/images/tag.png`} alt="" width={14} height={14} />
                  {genre}
                </AppLink>
              </li>
            ))}
          </ul>
        </div>
        <div className="show-summary-columns">
          <table className="summaryTable">
            <tbody>
              {plot && (
                <tr>
                  <td colSpan={2} className="show-plot">
                    {expanded || plot.length <= 250 ? plot : `${plot.slice(0, 250)}…`}
                    {plot.length > 250 && (
                      <button
                        type="button"
                        className="plain-button"
                        onClick={() => setExpanded(!expanded)}
                      >
                        {expanded ? "show less" : "show more"}
                      </button>
                    )}
                  </td>
                </tr>
              )}
              <ShowSummaryQualities show={show} />
              {rows
                .filter(([, value]) => value)
                .map(([label, value]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{value}</td>
                  </tr>
                ))}
              <ShowSummaryFilters release={show.config.release} filters={filters} />
              {groupRows(show)
                .filter(([, value]) => value)
                .map(([label, value]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{value}</td>
                  </tr>
                ))}
              {!!show.config.airdateOffset && (
                <tr>
                  <th scope="row">Daily search offset:</th>
                  <td>{show.config.airdateOffset} hours</td>
                </tr>
              )}
              {show.config.locationValid !== false && show.size !== undefined && show.size >= 0 && (
                <tr>
                  <th scope="row">Size:</th>
                  <td>{show.size === 0 ? "0.00 B" : episodeFileSize(show.size)}</td>
                </tr>
              )}
            </tbody>
          </table>
          <ShowFlags
            show={show}
            subtitlesEnabled={!!configuration.data?.subtitles?.enabled}
            forceSeasonFolders={configuration.data?.main?.namingForceFolders}
          />
        </div>
      </div>
    </div>
  );
}

function summaryRows(show: LibraryShow): [string, string][] {
  const rows: [string, string][] = [
    ["Originally Airs:", [show.airs, show.network].filter(Boolean).join(" on ")],
    ["Show Status:", show.status ?? ""],
    ["Default EP Status:", show.config.defaultEpisodeStatus ?? ""],
    [
      "Location:",
      `${show.config.location ?? ""}${show.config.locationValid === false ? " (Missing)" : ""}`,
    ],
    [
      "Scene Name:",
      show.config.aliases
        ?.filter((alias) => alias.season === -1)
        .map((alias) => alias.title)
        .join(", ") ?? "",
    ],
  ];
  return rows;
}

function groupRows(show: LibraryShow): [string, string][] {
  return [
    ["Wanted Groups:", show.config.release?.whitelist?.join(", ") ?? ""],
    ["Unwanted Groups:", show.config.release?.blacklist?.join(", ") ?? ""],
  ];
}
