import { webRoot } from "../../lib/api";
import { DisplayDate } from "../../components/DisplayDate";
import { EpisodeSelectionCell } from "./EpisodeSelectionCell";
import { EpisodeSelectionHeader } from "./EpisodeSelectionHeader";
import { EpisodeTitleCell } from "./EpisodeTitleCell";
import { EpisodeStatusCell } from "./EpisodeStatusCell";
import { EpisodeSceneCell } from "./EpisodeSceneCell";
import { EpisodeSubtitlesCell } from "./EpisodeSubtitlesCell";
import { EpisodeSearchActions } from "./EpisodeSearchActions";
import { episodeFileSize, type EpisodeColumn } from "./episode-table-features";
import { episodeAirDate, type EpisodeDateFormat } from "./episode-air-date";
export interface EpisodeColumnOptions {
  slug: string;
  anime?: boolean;
  scene?: boolean;
  subtitles?: boolean;
  qualities: Map<number, string>;
  qualityKeys?: Map<number, string>;
  dateFormat?: EpisodeDateFormat;
}
export function createEpisodeColumns(options: EpisodeColumnOptions): EpisodeColumn[] {
  const columns: EpisodeColumn[] = [
    {
      id: "selection",
      header: EpisodeSelectionHeader,
      cell: EpisodeSelectionCell,
      enableSorting: false,
      enableColumnFilter: false,
      enableHiding: false,
    },
    { id: "season", accessorKey: "season", header: "Season", sortFn: "basic", enableHiding: false },
    ...(["Nfo", "Tbn"] as const).map((kind) => ({
      id: `content.has${kind}`,
      header: kind.toUpperCase(),
      accessorFn: (episode: import("./library-data").Episode) =>
        episode.content?.[`has${kind}`] ? "Yes" : "No",
      enableSorting: false,
      cell: ({
        row,
      }: import("@tanstack/react-table").CellContext<
        typeof import("./episode-table-features").episodeTableFeatures,
        import("./library-data").Episode,
        unknown
      >) => (
        <img
          src={`${webRoot}/images/${kind.toLowerCase()}${row.original.content?.[`has${kind}`] ? "" : "-no"}.gif`}
          alt={row.original.content?.[`has${kind}`] ? "Yes" : "No"}
          width={23}
          height={11}
        />
      ),
    })),
    {
      id: "episode",
      accessorKey: "episode",
      header: "Episode",
      sortFn: "basic",
      cell: ({ row }) => <span title={row.original.file?.location}>{row.original.episode}</span>,
    },
  ];
  if (options.anime)
    columns.push({
      id: "absoluteNumber",
      accessorKey: "absoluteNumber",
      header: "Abs. #",
      sortFn: "basic",
    });
  if (options.scene)
    columns.push({
      id: "scene",
      header: "Scene",
      accessorFn: (episode) =>
        `${episode.scene?.season ?? episode.season}x${episode.scene?.episode ?? episode.episode}`,
      cell: ({ row }) => <EpisodeSceneCell slug={options.slug} episode={row.original} />,
    });
  if (options.scene && options.anime)
    columns.push({
      id: "sceneAbsolute",
      header: "Scene Abs. #",
      accessorFn: (episode) => episode.scene?.absoluteNumber ?? episode.absoluteNumber,
      cell: ({ row }) => <EpisodeSceneCell slug={options.slug} episode={row.original} absolute />,
    });
  columns.push(
    {
      id: "title",
      accessorKey: "title",
      header: "Title",
      cell: ({ row }) => <EpisodeTitleCell episode={row.original} />,
    },
    {
      id: "file.location",
      accessorFn: (episode) =>
        episode.file?.name ?? episode.file?.location?.split(/[\\/]/).pop() ?? "",
      header: "File",
      cell: ({ row, getValue }) => (
        <span title={row.original.file?.location}>{String(getValue())}</span>
      ),
    },
    {
      id: "file.size",
      accessorFn: (episode) => episode.file?.size ?? 0,
      header: "Size",
      sortFn: "basic",
      cell: ({ row }) => episodeFileSize(row.original.file?.size ?? 0),
    },
    {
      id: "airDate",
      accessorFn: (episode) => episodeAirDate(episode.airDate, options.dateFormat),
      header: "Air date",
      enableSorting: false,
      cell: ({ row }) => (
        <span className="episode-air-date">
          <DisplayDate value={row.original.airDate} empty="" />
        </span>
      ),
    },
  );
  if (options.subtitles)
    columns.push({
      id: "subtitles",
      header: "Subtitles",
      accessorFn: (episode) => episode.subtitles?.join(", ") ?? "",
      cell: ({ row }) => <EpisodeSubtitlesCell slug={options.slug} episode={row.original} />,
    });
  columns.push(
    {
      id: "status",
      accessorKey: "status",
      header: "Status",
      cell: ({ row }) => (
        <EpisodeStatusCell
          slug={options.slug}
          episode={row.original}
          quality={options.qualities.get(row.original.quality ?? 0) ?? "Unknown"}
          qualityKey={options.qualityKeys?.get(row.original.quality ?? 0) ?? "unknown"}
        />
      ),
    },
    {
      id: "quality",
      header: "Quality",
      accessorFn: (episode) => options.qualities.get(episode.quality ?? 0) ?? "Unknown",
    },
    {
      id: "search",
      header: "Search",
      enableSorting: false,
      enableColumnFilter: false,
      cell: ({ row }) => <EpisodeSearchActions slug={options.slug} episode={row.original} />,
    },
  );
  return columns;
}
