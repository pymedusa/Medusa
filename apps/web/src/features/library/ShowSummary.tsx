import { ShowExternalLinks } from "./ShowExternalLinks";
import { ShowFlags } from "./ShowFlags";
import { useState } from "react";
import { AppLink } from "../../components/AppLink";
import { ShowPoster } from "./ShowPoster";
import { ShowQuality } from "./ShowQuality";
import type { LibraryShow } from "./library-data";

export function ShowSummary({ show }: { show: LibraryShow }) {
  const [expanded, setExpanded] = useState(false);
  const rows = summaryRows(show);
  const plot = show.plot ?? "";
  return (
    <div id="summaryBackground" className="legacy-show-details">
      <ShowPoster slug={show.id.slug} title={show.title} />
      <div className="show-info-container">
        <div className="show-summary-banner">
          <ShowPoster slug={show.id.slug} title={show.title} type="banner" hideWhenMissing />
        </div>
        <div className="show-metadata-badges">
          {show.rating?.imdb && (
            <span
              className="show-rating"
              title={`${show.rating.imdb.rating} / 10 Stars, ${show.rating.imdb.votes} Votes`}
            >
              <span aria-hidden="true">★</span> {show.rating.imdb.rating}/10
            </span>
          )}
          {show.year?.start && <span>({show.year.start})</span>}{" "}
          {show.runtime && <span>{show.runtime} minutes</span>} <ShowExternalLinks show={show} />
        </div>
        <ul className="show-genres">
          {show.genres?.map((genre) => (
            <li key={genre}>
              <AppLink
                href={`https://trakt.tv/shows/popular/?genres=${encodeURIComponent(genre.toLowerCase().replaceAll(" ", "-"))}`}
              >
                {genre}
              </AppLink>
            </li>
          ))}
        </ul>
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
              <tr>
                <th scope="row">Allowed Qualities:</th>
                <td>
                  <ShowQuality values={show.config.qualities?.allowed ?? []} />
                </td>
              </tr>
              {!!show.config.qualities?.preferred.length && (
                <tr>
                  <th scope="row">Preferred Qualities:</th>
                  <td>
                    <ShowQuality values={show.config.qualities.preferred} />
                  </td>
                </tr>
              )}
              {rows
                .filter(([, value]) => value)
                .map(([label, value]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{value}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          <ShowFlags show={show} />
        </div>
      </div>
    </div>
  );
}

function summaryRows(show: LibraryShow): [string, string][] {
  const release = show.config.release;
  const rows: [string, string][] = [
    ["Originally Airs:", [show.airs, show.network].filter(Boolean).join(" on ")],
    ["Show Status:", show.status ?? ""],
    ["Default EP Status:", show.config.defaultEpisodeStatus ?? ""],
    [
      "Location:",
      `${show.config.location ?? ""}${show.config.locationValid === false ? " (Missing)" : ""}`,
    ],
    ["Required Words:", release?.requiredWords?.join(", ") ?? ""],
    ["Ignored Words:", release?.ignoredWords?.join(", ") ?? ""],
    ["Wanted Groups:", release?.whitelist?.join(", ") ?? ""],
    ["Unwanted Groups:", release?.blacklist?.join(", ") ?? ""],
  ];
  return rows;
}
