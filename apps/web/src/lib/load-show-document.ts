import { notFound } from "@tanstack/react-router";
import type { QueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./api";
import { queryKeys } from "./query-keys";
import { isShowDocument, showDocumentSlug } from "./show-document";
import type { LibraryShow } from "../features/library/library-data";

export async function loadShowDocument(
  location: { pathname: string; searchStr: string },
  client: QueryClient,
) {
  if (!isShowDocument(location.pathname)) return;
  const slug = showDocumentSlug(location.searchStr);
  if (!slug) throw notFound();
  try {
    await client.fetchQuery({
      queryKey: queryKeys.show({ slug }),
      queryFn: () => api<LibraryShow>(`series/${slug}?detailed=true`),
      staleTime: 30_000,
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) throw notFound();
    throw error;
  }
}
