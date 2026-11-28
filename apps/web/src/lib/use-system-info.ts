import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
export interface SystemInfo {
  branch: string | null;
  memoryUsage?: string;
  memoryPeak?: string;
  schedulers: { key: string; nextRun: number | null }[];
}
export function useSystemInfo() {
  return useQuery({
    queryKey: ["system"],
    queryFn: () => api<SystemInfo>("config/system"),
    refetchInterval: 60_000,
  });
}
