import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { jsonBody } from "../activity/data";

type BacklogPreferences = { period: string; status: string };
type Layout = { backlogOverview?: Partial<BacklogPreferences> };

export function useBacklogPreferences() {
  const client = useQueryClient();
  const layout = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<Layout>("config/layout"),
  });
  const preferences = { period: "all", status: "all", ...layout.data?.backlogOverview };
  const save = useMutation({
    mutationFn: (backlogOverview: BacklogPreferences) =>
      api("config/main", { ...jsonBody({ layout: { backlogOverview } }), method: "PATCH" }),
    onSuccess: async (_result, backlogOverview) => {
      client.setQueryData<Layout>(["library-layout"], (previous) => ({
        ...previous,
        backlogOverview,
      }));
      await refreshConfiguration(client, { layout: { backlogOverview } });
    },
  });
  return { ...preferences, layout, save };
}
