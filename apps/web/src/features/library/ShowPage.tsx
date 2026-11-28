import { ShowActions } from "./ShowActions";
import { queryKeys } from "../../lib/query-keys";
import { SeasonNavigation } from "./SeasonNavigation";
import { useSeasonJump } from "./useSeasonJump";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { AppLink } from "../../components/AppLink";
import { api } from "../../lib/api";
import { useShowDocument } from "../../lib/use-show-document";
import { AliasesEditor } from "./AliasesEditor";
import { ChangeIndexerPanel } from "./ChangeIndexerPanel";
import { EpisodesPanel } from "./EpisodesPanel";
import { SearchTemplatesEditor } from "./SearchTemplatesEditor";
import { ShowAdvancedForm } from "./ShowAdvancedForm";
import { ShowEditForm } from "./ShowEditForm";
import { ShowSummary } from "./ShowSummary";
import { errorText, json, showPath } from "./library-data";
import "./library.css";

export function ShowPage({ slug, mode }: { slug: string; mode?: string }) {
  const seasonJump = useSeasonJump(slug);
  const client = useQueryClient();
  const navigate = useNavigate();
  const [tab, setTab] = useState("Main");
  const [visitedTabs, setVisitedTabs] = useState(["Main"]);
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
                onClick={() => {
                  setTab(name);
                  setVisitedTabs((tabs) => (tabs.includes(name) ? tabs : [...tabs, name]));
                }}
              >
                {name}
              </button>
            ))}
          </div>
          {visitedTabs.map((panel) => (
            <div
              key={`${slug}:${panel}`}
              role="tabpanel"
              hidden={tab !== panel}
              id={`show-settings-${panel.replaceAll(" ", "-")}`}
              aria-labelledby={`show-tab-${panel.replaceAll(" ", "-")}`}
            >
              {panel === "Main" && <ShowEditForm key={slug} show={current} />}
              {panel === "Format" && <ShowAdvancedForm key={slug} show={current} />}
              {panel === "Advanced" && (
                <>
                  <AliasesEditor slug={slug} />
                  <ChangeIndexerPanel show={current} />
                </>
              )}
              {panel === "Search Templates" && <SearchTemplatesEditor key={slug} show={current} />}
            </div>
          ))}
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
