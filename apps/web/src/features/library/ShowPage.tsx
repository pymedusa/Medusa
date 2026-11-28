import { queryKeys } from "../../lib/query-keys";
import { SeasonNavigation } from "./SeasonNavigation";
import { useSeasonJump } from "./useSeasonJump";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { AppLink } from "../../components/AppLink";
import { api } from "../../lib/api";
import { AliasesEditor } from "./AliasesEditor";
import { ChangeIndexerPanel } from "./ChangeIndexerPanel";
import { EpisodesPanel } from "./EpisodesPanel";
import { SearchTemplatesEditor } from "./SearchTemplatesEditor";
import { ShowAdvancedForm } from "./ShowAdvancedForm";
import { ShowEditForm } from "./ShowEditForm";
import { ShowSummary } from "./ShowSummary";
import { errorText, json, showPath, type LibraryShow } from "./library-data";
import "./library.css";

export function ShowPage({ slug, mode }: { slug: string; mode?: string }) {
  const seasonJump = useSeasonJump(slug);
  const client = useQueryClient();
  const navigate = useNavigate();
  const [tab, setTab] = useState("Main");
  const show = useQuery({
    queryKey: queryKeys.show({ slug }),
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
      <nav className="legacy-show-navigation" aria-label="Show actions">
        <AppLink href={showPath(slug)}>Show</AppLink>
        <AppLink href={showPath(slug, "editShow")}>Edit</AppLink>
        <button
          className="plain-button"
          type="button"
          disabled={action.isPending}
          onClick={() => action.mutate("pause")}
        >
          {current.config.paused ? "Resume" : "Pause"}
        </button>
        <button
          className="plain-button"
          type="button"
          disabled={action.isPending}
          onClick={() => {
            if (window.confirm(`Remove ${current.title} from Medusa? Files will stay on disk.`))
              action.mutate("remove");
          }}
        >
          Remove
        </button>
        <button
          className="plain-button"
          type="button"
          disabled={action.isPending}
          onClick={() => action.mutate("rescan")}
        >
          Rescan files
        </button>
        <button
          className="plain-button"
          type="button"
          disabled={action.isPending}
          onClick={() => action.mutate("update")}
        >
          Force Full Update
        </button>
        <AppLink href={showPath(slug, "testRename")}>Preview Rename</AppLink>
      </nav>
      <h1>{mode === "edit" ? `Edit ${current.title}` : current.title}</h1>
      {mode !== "edit" && <SeasonNavigation slug={slug} onJump={seasonJump.jump} />}
      {action.error && (
        <p className="error" role="alert">
          {errorText(action.error)}
        </p>
      )}
      {action.isSuccess && <output>Operation queued.</output>}
      {mode === "edit" ? (
        <>
          <div className="legacy-show-edit-tabs" role="tablist" aria-label="Show settings">
            {["Main", "Format", "Advanced", "Search Templates"].map((name) => (
              <button
                role="tab"
                type="button"
                aria-selected={tab === name}
                aria-controls={`show-settings-${name.replaceAll(" ", "-")}`}
                id={`show-tab-${name.replaceAll(" ", "-")}`}
                key={name}
                onClick={() => setTab(name)}
              >
                {name}
              </button>
            ))}
          </div>
          <div
            role="tabpanel"
            id={`show-settings-${tab.replaceAll(" ", "-")}`}
            aria-labelledby={`show-tab-${tab.replaceAll(" ", "-")}`}
          >
            {tab === "Main" && <ShowEditForm key={slug} show={current} />}
            {tab === "Format" && <ShowAdvancedForm key={slug} show={current} />}
            {tab === "Advanced" && (
              <>
                <AliasesEditor slug={slug} />
                <ChangeIndexerPanel show={current} />
              </>
            )}
            {tab === "Search Templates" && <SearchTemplatesEditor key={slug} show={current} />}
          </div>
        </>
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
