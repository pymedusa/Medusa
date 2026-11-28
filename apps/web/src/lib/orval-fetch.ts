import { api } from "./api";
export function orvalFetch<T>(url: string, options?: RequestInit): Promise<T> {
  return api<T>(url.replace(/^.*\/api\/v2\//, ""), options);
}
