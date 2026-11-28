import { useQuery } from "@tanstack/react-query";
import { notFound } from "@tanstack/react-router";
import { api, ApiError } from "./api";
import { queryKeys } from "./query-keys";
import { validShowSlug } from "./show-document";
import type { LibraryShow } from "../features/library/library-data";

export function useShowDocument(slug: string) {
  const valid = validShowSlug(slug);
  const show = useQuery({
    queryKey: queryKeys.show({ slug }),
    queryFn: () => api<LibraryShow>(`series/${slug}?detailed=true`),
    enabled: valid,
  });
  if (!valid || (show.error instanceof ApiError && show.error.status === 404)) throw notFound();
  return show;
}
