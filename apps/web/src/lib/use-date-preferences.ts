import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { DatePreferences } from "./display-time";
const defaults: DatePreferences = {};
export function useDatePreferences() {
  const query = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<DatePreferences>("config/layout"),
  });
  return query.data ?? defaults;
}
