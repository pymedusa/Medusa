import { ShowActions } from "./ShowActions";
import { queryKeys } from "../../lib/query-keys";
import { SeasonNavigation } from "./SeasonNavigation";
import { useSeasonJump } from "./useSeasonJump";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { AppLink } from "../../components/AppLink";
import { api } from "../../lib/api";
import { useShowDocument } from "../../lib/use-show-document";
import { EpisodesPanel } from "./EpisodesPanel";
import { ShowEditForm } from "./ShowEditForm";
import { ShowSummary } from "./ShowSummary";
import { errorText, json, showPath } from "./library-data";
import "./library.css";

export function ShowPage({ slug, mode }: { slug: string; mode?: string }) {
  const seasonJump = useSeasonJump(slug);
  const client = useQueryClient();
  const navigate = useNavigate();
  const show = useShowDocument(slug);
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
      await client.invalidateQueries({ queryKey: ["shows"] });
      if (operation === "remove") await navigate({ to: "/home" });
      else await client.invalidateQueries({ queryKey: queryKeys.show({ slug }) });
    },
  });
  if (show.isPending) return <output>Loading show…</output>;
  if (show.error || !show.data)
    return (
      <p className="error" role="alert">
        {errorText(show.error ?? "Show not found")}
      </p>
    );
  const current = show.data;
  return (
    <section className="legacy-show-page">
      <ShowActions show={current} pending={action.isPending} onAction={action.mutate} />
      <div className={mode === "edit" ? undefined : "show-title-row"}>
        <h1>
          {mode === "edit" ? (
            <>
              Edit Show - <AppLink href={showPath(slug)}>{current.title}</AppLink>
            </>
          ) : (
            current.title
          )}
        </h1>
        {mode !== "edit" && <SeasonNavigation slug={slug} onJump={seasonJump.jump} />}
      </div>
      {action.error && (
        <p className="error" role="alert">
          {errorText(action.error)}
        </p>
      )}
      {action.isSuccess && <output>Operation queued.</output>}
      {mode === "edit" ? (
        <ShowEditForm key={slug} show={current} />
      ) : (
        <>
          <ShowSummary show={current} />
          <EpisodesPanel
            slug={slug}
            seasonJump={seasonJump.request}
            qualities={current.config.qualities}
            scene={current.config.scene}
            anime={current.config.anime}
            subtitles={current.config.subtitlesEnabled}
          />
        </>
      )}
    </section>
  );
}
