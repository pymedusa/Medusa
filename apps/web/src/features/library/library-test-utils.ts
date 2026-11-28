import { createElement, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { Episode, LibraryShow } from "./library-data";
export const exampleShow = {
  id: { slug: "tvmaze83", tvmaze: 83 },
  title: "Example Show",
  indexer: "tvmaze",
  language: "en",
  config: {
    location: "/tv/Example",
    qualities: { allowed: [4], preferred: [] },
    seasonFolders: true,
  },
} satisfies LibraryShow;
export const exampleEpisode: Episode = {
  slug: "s01e02",
  season: 1,
  episode: 2,
  title: "The episode",
  status: "Downloaded",
  quality: 4,
};
export function renderLibrary(element: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return { client, ...render(createElement(QueryClientProvider, { client }, element)) };
}
