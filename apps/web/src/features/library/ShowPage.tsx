import { AppLink } from "../../components/AppLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { EpisodesPanel } from "./EpisodesPanel";
import { ShowEditForm } from "./ShowEditForm";
import { errorText, json, showKey, showPath, type LibraryShow } from "./library-data";

export function ShowPage({ slug, mode }: { slug: string; mode?: string }) {
  const client = useQueryClient();
  const show = useQuery({
    queryKey: showKey(slug),
    queryFn: () => api<LibraryShow>(`series/${slug}?detailed=true`),
  });
  const action = useMutation({
    mutationFn: (operation: "pause" | "update" | "rescan" | "remove") => {
      if (operation === "pause")
        return api(
          `series/${slug}`,
          json("PATCH", { config: { paused: !show.data?.config.paused } }),
        );
      if (operation === "remove") return api(`series/${slug}`, { method: "DELETE" });
      return api("massupdate", json("POST", { [operation]: [slug] }));
    },
    onSuccess: async (_, operation) => {
      if (operation === "remove") window.location.assign("/library");
      else {
        await client.invalidateQueries({ queryKey: showKey(slug) });
        await client.invalidateQueries({ queryKey: ["shows"] });
      }
    },
  });
  if (show.isPending) return <p role="status">Loading show…</p>;
  if (show.error || !show.data)
    return (
      <p className="error" role="alert">
        {errorText(show.error ?? "Show not found")}
      </p>
    );
  const current = show.data;
  return (
    <section>
      <AppLink href="/library">← Your shows</AppLink>
      <div className="page-heading">
        <div>
          <h1>{current.title}</h1>
          <p className="muted">
            {[current.network, current.status, current.airs].filter(Boolean).join(" · ")}
          </p>
        </div>
        <AppLink
          className="button secondary"
          href={`${showPath(slug)}/${mode === "edit" ? "" : "edit"}`}
        >
          {mode === "edit" ? "View show" : "Edit show"}
        </AppLink>
      </div>
      {mode === "edit" ? (
        <ShowEditForm key={slug} show={current} />
      ) : (
        <>
          <div className="panel">
            <p>{current.plot || "No overview available."}</p>
            <p className="muted">{current.genres?.join(" · ")}</p>
            <div className="toolbar">
              <button
                type="button"
                className="button"
                disabled={action.isPending}
                onClick={() => action.mutate("pause")}
              >
                {current.config.paused ? "Resume monitoring" : "Pause monitoring"}
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={action.isPending}
                onClick={() => action.mutate("update")}
              >
                Update metadata
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={action.isPending}
                onClick={() => action.mutate("rescan")}
              >
                Rescan files
              </button>
              <AppLink className="button secondary" href={`${showPath(slug)}/rename`}>
                Preview rename
              </AppLink>
              <button
                type="button"
                className="button secondary"
                disabled={action.isPending}
                onClick={() => {
                  if (
                    window.confirm(`Remove ${current.title} from Medusa? Files will stay on disk.`)
                  )
                    action.mutate("remove");
                }}
              >
                Remove show
              </button>
            </div>
            {action.error && (
              <p className="error" role="alert">
                {errorText(action.error)}
              </p>
            )}
            {action.isSuccess && <p role="status">Operation queued.</p>}
          </div>
          <EpisodesPanel slug={slug} />
        </>
      )}
    </section>
  );
}
