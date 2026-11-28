import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { json } from "./library-data";
interface Layout {
  show?: { specials?: boolean; [key: string]: unknown };
}
export function useShowSpecials() {
  const client = useQueryClient();
  const layout = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<Layout>("config/layout"),
  });
  const save = useMutation({
    mutationFn: (specials: boolean) =>
      api("config/main", json("PATCH", { layout: { show: { ...layout.data?.show, specials } } })),
    onSuccess: (_, specials) => {
      client.setQueryData<Layout>(["library-layout"], (previous) => ({
        ...previous,
        show: { ...previous?.show, specials },
      }));
      return refreshConfiguration(client, { layout: { show: { specials } } });
    },
  });
  return {
    showSpecials: layout.data?.show?.specials ?? true,
    toggle: () => save.mutate(!(layout.data?.show?.specials ?? true)),
    error: save.error,
    pending: save.isPending,
  };
}
