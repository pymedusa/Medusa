import { useState } from "react";
import { AliasesEditor } from "./AliasesEditor";
import { ChangeIndexerPanel } from "./ChangeIndexerPanel";
import { SearchTemplatesEditor } from "./SearchTemplatesEditor";
import { ShowEditMain } from "./ShowEditMain";
import { ShowEditFormat } from "./ShowEditFormat";
import { ShowAdvancedForm } from "./ShowAdvancedForm";
import { useShowEditForm } from "./use-show-edit-form";
import { errorText, type LibraryShow } from "./library-data";
import "./show-edit.css";
export function ShowEditForm({ show }: { show: LibraryShow }) {
  const [tab, setTab] = useState("Main");
  const [visited, setVisited] = useState<string[]>(["Main"]);
  const { form, save, settings } = useShowEditForm(show);
  return (
    <div className="show-edit-form">
      <form.Field name="draft">
        {(field) => {
          const tabs = [
            "Main",
            "Format",
            "Advanced",
            ...(field.state.value.templates ? ["Search Templates"] : []),
          ];
          const active = tabs.includes(tab) ? tab : "Format";
          const props = {
            draft: field.state.value,
            onChange: (patch: Partial<typeof field.state.value>) =>
              field.handleChange({ ...field.state.value, ...patch }),
            settings: settings.data,
          };
          return (
            <>
              <div className="legacy-show-edit-tabs" role="tablist" aria-label="Show settings">
                {tabs.map((name) => (
                  <button
                    key={name}
                    type="button"
                    role="tab"
                    id={`show-tab-${name.replaceAll(" ", "-")}`}
                    aria-selected={active === name}
                    aria-controls={`show-settings-${name.replaceAll(" ", "-")}`}
                    onClick={() => {
                      setTab(name);
                      setVisited((values) => (values.includes(name) ? values : [...values, name]));
                    }}
                  >
                    {name}
                  </button>
                ))}
              </div>
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  void form.handleSubmit();
                }}
              >
                {(["Main", "Format", "Advanced"] as const).map((name) => (
                  <div
                    key={name}
                    className="show-edit-panel"
                    role="tabpanel"
                    hidden={active !== name}
                    id={`show-settings-${name}`}
                    aria-labelledby={`show-tab-${name}`}
                  >
                    {name === "Main" ? (
                      <ShowEditMain {...props} slug={show.id.slug} />
                    ) : name === "Format" ? (
                      <ShowEditFormat {...props} />
                    ) : (
                      <ShowAdvancedForm {...props} />
                    )}
                  </div>
                ))}
                {field.state.meta.errors.map((error, index) => (
                  <p className="error" role="alert" key={index}>
                    {error?.message}
                  </p>
                ))}
                {save.error && (
                  <p className="error" role="alert">
                    {errorText(save.error)}
                  </p>
                )}
                {settings.error && (
                  <p className="error" role="alert">
                    {errorText(settings.error)}
                  </p>
                )}
                {save.isSuccess && (
                  <output className="success">
                    Show settings saved. You may need to Rescan files or Force Full Update.
                  </output>
                )}
                {active !== "Search Templates" && (
                  <button type="submit" className="button show-edit-save" disabled={save.isPending}>
                    {save.isPending ? "Saving..." : "Save Changes"}
                  </button>
                )}
              </form>
              {visited.includes("Advanced") && (
                <div hidden={active !== "Advanced"} className="show-edit-extras">
                  <AliasesEditor slug={show.id.slug} />
                  <ChangeIndexerPanel show={show} />
                </div>
              )}
              {visited.includes("Search Templates") && (
                <div
                  role="tabpanel"
                  hidden={active !== "Search Templates"}
                  className="show-edit-panel"
                  id="show-settings-Search-Templates"
                  aria-labelledby="show-tab-Search-Templates"
                >
                  <SearchTemplatesEditor
                    show={{
                      ...show,
                      config: { ...show.config, templates: field.state.value.templates },
                    }}
                  />
                </div>
              )}
            </>
          );
        }}
      </form.Field>
    </div>
  );
}
