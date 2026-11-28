import { DbClient, collectionOptions } from "@tanstack/react-db";
import { queryCollectionOptions } from "@tanstack/query-db-collection";
import type { QueryClient } from "@tanstack/react-query";
import { queryClient } from "./query-client";
import { fetchAll } from "./api";
import type { Show } from "./types";
export const dbClient = new DbClient({ queryClient });
export const showsCollection = collectionOptions("shows", (client) =>
  queryCollectionOptions({
    queryKey: ["shows"],
    queryClient: client.requireDependency<QueryClient>("queryClient"),
    queryFn: () => fetchAll<Show>("series"),
    getKey: (show: Show) => show.id.slug,
  }),
);
