import { queryKeys } from "../../lib/query-keys";
import type { SortingState, PaginationState, Updater } from "@tanstack/react-table";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiPage, webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { jsonBody, record, rows } from "./data";
import type { Row } from "./data";
export function useHistory(downloads: boolean) {
  const client = useQueryClient();
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 25 });
  const [sorting, setSorting] = useState<SortingState>([{ id: "actionDate", desc: true }]);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const page = pagination.pageIndex + 1;
  function changeFilters(next: Record<string, string>) {
    setFilters(next);
    setPagination((value) => ({ ...value, pageIndex: 0 }));
  }
  function changeSorting(updater: Updater<SortingState>) {
    setSorting((value) => (typeof updater === "function" ? updater(value) : updater));
    setPagination((value) => ({ ...value, pageIndex: 0 }));
  }
  const [confirm, setConfirm] = useState("");
  const [selectedLayout, selectLayout] = useState<string | null>(null);
  function setLayout(value: string) {
    selectLayout(value);
    setPagination((current) => ({ ...current, pageIndex: 0 }));
  }
  const settings = useQuery({
    queryKey: ["layout-settings"],
    queryFn: () => api<Row>("config/layout"),
  });
  const layout = downloads
    ? "detailed"
    : (selectedLayout ?? String(settings.data?.history ?? "detailed"));
  const limit = pagination.pageSize;
  const saveLayout = useMutation({
    mutationFn: (value: string) =>
      api("config/main", { ...jsonBody({ layout: { history: value } }), method: "PATCH" }),
    onSuccess: (_result, history) => refreshConfiguration(client, { layout: { history } }),
  });
  const title = downloads ? "Downloads" : "History";
  const params = new URLSearchParams({
    page: String(page),
    limit: String(limit),
    sort: JSON.stringify(
      sorting.map((item) => ({ field: item.id, type: item.desc ? "desc" : "asc" })),
    ),
    filter: JSON.stringify({
      columnFilters: {
        ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== "")),
        ...(downloads ? { statusName: 2 } : {}),
      },
    }),
  });
  if (layout === "compact") params.set("compact", "true");
  const query = useQuery({
    queryKey: [...queryKeys.history({ page, downloads, layout, limit }), sorting, filters],
    queryFn: () => apiPage<Row>(`history?${params}`),
    refetchInterval: downloads ? 15000 : false,
  });
  const mutation = useMutation({
    mutationFn: (action: string) => webRequest(`history/${action}History`, { method: "POST" }),
    onSuccess: () => {
      setConfirm("");
      setPagination((current) => ({ ...current, pageIndex: 0 }));
      void client.invalidateQueries({ queryKey: ["history"] });
    },
  });
  const data =
    layout === "compact"
      ? rows(query.data?.data).map((group) => ({ ...record(rows(group.rows)[0]), ...group }))
      : rows(query.data?.data);
  return {
    page,
    limit,
    filters,
    changeFilters,
    remote: {
      sorting,
      onSortingChange: changeSorting,
      pagination,
      onPaginationChange: setPagination,
      total: query.data?.total ?? 0,
    },
    confirm,
    setConfirm,
    layout,
    setLayout,
    saveLayout,
    title,
    query,
    mutation,
    data,
  };
}
