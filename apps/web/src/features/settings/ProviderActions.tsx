import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import type { ConfigObject } from "./configuration";
export function ProviderActions({ provider }: { provider: ConfigObject }) {
  const queryClient = useQueryClient();
  const test = useMutation({
    mutationFn: () =>
      api<string>("providers/internal/operation", {
        method: "POST",
        body: JSON.stringify({ type: "TESTPROVIDER", providerId: provider.id }),
      }),
  });
  const remove = useMutation({
    mutationFn: () =>
      api(`providers/${String(provider.subType)}/${String(provider.id)}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["providers"] }),
  });
  const removable =
    ["newznab", "torznab", "torrentrss"].includes(String(provider.subType)) && !provider.default;
  return (
    <div>
      <div className="toolbar">
        <button
          className="button secondary"
          type="button"
          disabled={test.isPending}
          onClick={() => test.mutate()}
        >
          {test.isPending ? "Testing…" : "Test Provider"}
        </button>
        {removable && (
          <button
            className="button danger"
            type="button"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            Delete
          </button>
        )}
      </div>
      {test.isError && (
        <p className="error" role="alert">
          {test.error.message}
        </p>
      )}
      {test.isSuccess && <output>{String(test.data)}</output>}
      {remove.isError && (
        <p className="error" role="alert">
          {remove.error.message}
        </p>
      )}
    </div>
  );
}
