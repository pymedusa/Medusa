import { webRoot } from "../../lib/api";
interface ExternalShow {
  id: { slug: string; [key: string]: unknown };
  title: string;
  indexer?: unknown;
  externals?: unknown;
  imdbInfo?: unknown;
  xemNumbering?: unknown;
}
const indexers: Record<string, { url: string; icon: string }> = {
  tvdb: { url: "https://www.thetvdb.com/dereferrer/series/", icon: "thetvdb16.png" },
  tvmaze: { url: "https://www.tvmaze.com/shows/", icon: "tvmaze16.png" },
  tmdb: { url: "https://www.themoviedb.org/tv/", icon: "tmdb16.png" },
  imdb: { url: "https://www.imdb.com/title/", icon: "imdb16.png" },
  trakt: { url: "https://trakt.tv/shows/", icon: "trakt.png" },
};
export function ShowExternalLinks({ show }: { show: ExternalShow }) {
  const external = show.externals as Record<string, string | number> | undefined;
  const imdb = show.imdbInfo as { imdbId?: string } | undefined;
  const identifiers: Record<string, unknown> = {
    ...external,
    ...Object.fromEntries(Object.entries(show.id).filter(([, value]) => value)),
    ...(imdb?.imdbId ? { imdb: imdb.imdbId } : {}),
  };
  const primary = String(show.indexer ?? show.id.slug.replace(/\d+$/, ""));
  identifiers[primary] ??= show.id.slug.match(/\d+$/)?.[0];
  return (
    <span className="external-ids">
      {Object.entries(indexers)
        .sort(([a], [b]) => Number(b === primary) - Number(a === primary))
        .filter(([key]) => identifiers[key])
        .map(([key, info]) => (
          <a key={key} href={`${info.url}${identifiers[key]}`} title={key}>
            <img src={`${webRoot}/images/${info.icon}`} alt={key} width={16} height={16} />
          </a>
        ))}
      {Array.isArray(show.xemNumbering) && show.xemNumbering.length > 0 && (
        <a href={`https://thexem.info/search?q=${encodeURIComponent(show.title)}`}>
          <img src={`${webRoot}/images/xem.png`} alt="xem" width={16} height={16} />
        </a>
      )}
      {!!identifiers.tvdb && (
        <a href={`https://fanart.tv/series/${identifiers.tvdb}`}>
          <img src={`${webRoot}/images/fanart.tv.png`} alt="fanart.tv" width={16} height={16} />
        </a>
      )}
    </span>
  );
}
