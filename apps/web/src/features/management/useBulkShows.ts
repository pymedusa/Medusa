import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { RowSelectionState } from "@tanstack/react-table";
import { api, fetchAll } from "../../lib/api";
import type { Row } from "../activity/data";
import { jsonBody, rows, slug } from "../activity/data";
export function useBulkShows() {
  const client = useQueryClient();
  const [selection, setSelection] = useState<RowSelectionState>({});
  const query = useQuery({
    queryKey: ["manage-shows"],
    queryFn: () => fetchAll<Row>("series?detailed=true"),
  });
  const shows = rows(query.data);
  const selected = shows.filter((show) => selection[slug(show)]).map(slug);
  const mutation = useMutation({
    mutationFn: ({ path, data }: { path: string; data: unknown }) =>
      api<unknown>(path, jsonBody(data)),
    onSuccess: () => {
      setSelection({});
      void client.invalidateQueries({ queryKey: ["manage-shows"] });
      void client.invalidateQueries({ queryKey: ["shows"] });
    },
  });
  return { query, shows, selection, setSelection, selected, mutation };
}
