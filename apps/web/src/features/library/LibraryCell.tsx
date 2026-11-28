import { ShowNetwork } from "./ShowNetwork";
import { ShowExternalLinks } from "./ShowExternalLinks";
import { ShowPoster } from "./ShowPoster";
import { AppLink } from "../../components/AppLink";
import { webRoot } from "../../lib/api";
import type { CellContext } from "@tanstack/react-table";
import type { libraryTableFeatures } from "./use-library-table";
import type { Show } from "../../lib/types";
import { showPath } from "./library-data";

export function LibraryCell({
  row,
  column: definition,
  table,
  getValue,
}: CellContext<typeof libraryTableFeatures, Show, unknown>) {
  const show = row.original;
  const column = definition.id;
  const layout = table.options.meta!.layout;
  const stats = table.options.meta!.stats[show.id.slug];
  const value = getValue() as string | number;
  switch (column) {
    case "Show":
      return (
        <AppLink href={showPath(show.id.slug)}>
          {layout !== "simple" && (
            <ShowPoster
              slug={show.id.slug}
              title={show.title}
              type={layout === "banner" ? "banner" : "poster"}
            />
          )}
          <span className={layout === "banner" ? "visually-hidden" : ""}>{show.title}</span>
        </AppLink>
      );
    case "Network":
      return <ShowNetwork network={show.network} />;
    case "Indexer":
      return <ShowExternalLinks show={show} />;
    case "Downloads":
      return (
        <span className="show-downloads">
          <progress
            aria-label={`${show.title} downloaded episodes`}
            value={stats?.epDownloaded ?? 0}
            max={stats?.epTotal || 1}
          />
          {stats?.epDownloaded ?? 0} / {stats?.epTotal ?? 0}
        </span>
      );
    case "Active":
    case "Xem":
      return (
        <img width={16} height={16} src={`${webRoot}/images/${value}16.png`} alt={String(value)} />
      );
    case "Size":
      return `${(Number(value) / 1024 ** 3).toFixed(1)} GB`;
    default:
      return value;
  }
}
