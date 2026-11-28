import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { ConfigObject } from "./configuration";
export function useConfiguration() {
  return useQuery({
    queryKey: ["configuration"],
    queryFn: () => api<ConfigObject>("config"),
    staleTime: 30_000,
  });
}
