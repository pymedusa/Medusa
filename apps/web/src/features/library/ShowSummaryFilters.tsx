import { AppLink } from "../../components/AppLink";
import type { LibraryShow } from "./library-data";

export interface SummaryFilters {
  required?: string[];
  ignored?: string[];
  preferred?: string[];
  undesired?: string[];
}

export function ShowSummaryFilters({
  release,
  filters,
}: {
  release: LibraryShow["config"]["release"];
  filters?: SummaryFilters;
}) {
  return (
    <>
      {(["required", "ignored", "preferred", "undesired"] as const).map((key) => {
        const local =
          key === "required"
            ? release?.requiredWords
            : key === "ignored"
              ? release?.ignoredWords
              : [];
        const global = filters?.[key] ?? [];
        const excluded =
          key === "required"
            ? release?.requiredWordsExclude
            : key === "ignored"
              ? release?.ignoredWordsExclude
              : false;
        if (!local?.length && !global.length) return null;
        return (
          <tr key={key}>
            <th scope="row">{key[0]!.toUpperCase() + key.slice(1)} Words:</th>
            <td>
              {local?.join(", ")}
              {global.length > 0 && (
                <AppLink href="/config/search/#searchfilters" className="global-filter">
                  {local?.length ? (excluded ? " excluded from: " : " + ") : ""}
                  {global.join(", ")}
                </AppLink>
              )}
            </td>
          </tr>
        );
      })}
    </>
  );
}
