import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { queryKeys } from "../../lib/query-keys";
import { errorText, json, type LibraryShow } from "./library-data";

export function SearchReleaseGroup({ group, show }: { group?: string; show?: LibraryShow }) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: ({ list, add }: { list: "whitelist" | "blacklist"; add: boolean }) => {
      const current = show?.config.release?.[list] ?? [];
      const without = current.filter((value) => value.toLowerCase() !== group?.toLowerCase());
      return api(
        `series/${show!.id.slug}`,
        json("PATCH", { config: { release: { [list]: add ? [...without, group] : without } } }),
      );
    },
    onSuccess: async () => {
      setOpen(false);
      await client.invalidateQueries({ queryKey: queryKeys.show({ slug: show!.id.slug }) });
    },
  });
  return (
    <span className="search-release-group">
      {group || "—"}
      {show?.config.anime && group && (
        <>
          <button
            type="button"
            className="plain-button"
            aria-label={`Manage release group ${group}`}
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            ⓘ
          </button>
          {open && (
            <span className="search-group-controls">
              {(["whitelist", "blacklist"] as const).flatMap((list) =>
                [true, false].map((add) => (
                  <button
                    type="button"
                    key={`${list}:${add}`}
                    disabled={save.isPending}
                    onClick={() => save.mutate({ list, add })}
                  >
                    {add ? "Add to" : "Remove from"} {list}
                  </button>
                )),
              )}
              <button type="button" onClick={() => setOpen(false)}>
                Close
              </button>
            </span>
          )}
        </>
      )}
      {save.error && <span role="alert">{errorText(save.error)}</span>}
    </span>
  );
}
