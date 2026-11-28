import { useCallback, useLayoutEffect, type CSSProperties } from "react";
import { useWindowVirtualizer } from "@tanstack/react-virtual";
import type { Show } from "../../lib/types";
import type { ShowStats } from "./library-data";
import { ShowCard } from "./ShowCard";
import { useLibraryViewport } from "./use-library-viewport";

export function LibraryPosterGrid({
  shows,
  stats,
  posterSize,
}: {
  shows: Show[];
  stats: Record<string, ShowStats>;
  posterSize: number;
}) {
  // TanStack Virtual exposes a mutable instance; React Compiler must not cache its getters.
  "use no memo";
  const enabled = shows.length > 100;
  const { ref, width, offset, mobile } = useLibraryViewport<HTMLDivElement>(enabled);
  const cardWidth = mobile && width ? Math.min(posterSize, (width - 14) / 2) : posterSize;
  const columns = Math.max(1, Math.floor((width + 14) / (cardWidth + 14)));
  const getItemKey = useCallback(
    (index: number) => shows[index * columns]!.id.slug,
    [shows, columns],
  );
  // This component opts out of Compiler memoization above and renders the instance directly.
  // oxlint-disable-next-line react/incompatible-library
  const virtualizer = useWindowVirtualizer({
    count: Math.ceil(shows.length / columns),
    enabled,
    getItemKey,
    estimateSize: () => cardWidth * 1.5 + 130,
    overscan: 2,
    gap: 14,
    scrollMargin: offset,
    initialRect: { width: window.innerWidth, height: window.innerHeight },
    useAnimationFrameWithResizeObserver: true,
  });
  useLayoutEffect(() => {
    if (enabled) virtualizer.measure();
  }, [enabled, columns, cardWidth, virtualizer]);
  return (
    <div
      ref={ref}
      className={`legacy-poster-grid layout-poster${enabled ? " library-virtual-posters" : ""}`}
      data-library-show-count={shows.length}
      data-library-columns={enabled ? columns : undefined}
      style={
        {
          "--poster-size": `${posterSize}px`,
          ...(enabled ? { height: virtualizer.getTotalSize() } : {}),
        } as CSSProperties
      }
    >
      {enabled
        ? virtualizer.getVirtualItems().map((item) => (
            <div
              key={item.key}
              ref={virtualizer.measureElement}
              data-index={item.index}
              className="library-virtual-poster-row"
              style={{ transform: `translateY(${item.start - offset}px)` }}
            >
              {shows.slice(item.index * columns, (item.index + 1) * columns).map((show, column) => (
                <ShowCard
                  key={show.id.slug}
                  show={show}
                  stats={stats[show.id.slug]}
                  index={item.index * columns + column}
                  total={shows.length}
                />
              ))}
            </div>
          ))
        : shows.map((show, index) => (
            <ShowCard
              key={show.id.slug}
              show={show}
              stats={stats[show.id.slug]}
              index={index}
              total={shows.length}
            />
          ))}
    </div>
  );
}
