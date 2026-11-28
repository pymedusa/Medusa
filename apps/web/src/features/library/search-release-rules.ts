import type { LibraryShow } from "./library-data";
export interface ReleaseRules {
  ignored?: string[];
  required?: string[];
  undesired?: string[];
}
export function releaseWarnings(
  release: string,
  show: LibraryShow | undefined,
  rules: ReleaseRules,
) {
  const effective = (name: "ignored" | "required") => {
    const local = show?.config.release?.[`${name}Words`] ?? [];
    const global = rules[name] ?? [];
    return show?.config.release?.[`${name}WordsExclude`]
      ? global.filter((word) => !local.some((value) => value.toLowerCase() === word.toLowerCase()))
      : [...new Set([...global, ...local])];
  };
  const contains = (word: string) => release.toLowerCase().includes(word.toLowerCase());
  const ignored = effective("ignored").filter(contains);
  const required = effective("required");
  const undesired = (rules.undesired ?? []).filter(contains);
  return [
    ignored.length ? `Ignored words: ${ignored.join(", ")}` : "",
    required.length && !required.some(contains)
      ? `Missing required words: ${required.join(", ")}`
      : "",
    undesired.length ? `Undesired words: ${undesired.join(", ")}` : "",
  ].filter(Boolean);
}
