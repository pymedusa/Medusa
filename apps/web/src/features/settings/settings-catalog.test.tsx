import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { numericSettingLimits } from "./setting-limits";
import { ConfigurationForm } from "./ConfigurationForm";
import {
  fields,
  choices,
  getPath,
  setPath,
  initialValues,
  changedPatch,
  type ConfigObject,
  type FieldSpec,
} from "./configuration";

vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api).mockImplementation(async (path) => (path === "config" ? optionConfiguration : {}));
});
const optionConfiguration = {
  postprocessing: { multiEpStrings: { 1: "Repeat", 4: "Duplicate", 2: "Extend" } },
  main: { datePresets: ["%d/%m/%Y", "%Y-%m-%d"], timePresets: ["%H:%M:%S", "%I:%M:%S %p"] },
  indexers: {
    indexers: { tvdb: { id: 1, name: "TheTVDB" }, tvmaze: { id: 3, name: "TVmaze" } },
    main: { validLanguages: ["en", "nl"], traktIndexers: { tvdb: true, tvmaze: true } },
  },
  consts: {
    statuses: [
      { key: "skipped", value: 5, name: "Skipped" },
      { key: "ignored", value: 7, name: "Ignored" },
      { key: "archived", value: 6, name: "Archived" },
    ],
  },
};
const bespoke = new Set([
  "rootDirs",
  "showDefaults.quality",
  "layout.themeName",
  "subtitles.services",
  "logs.custom",
  "subtitles.languages",
  "recommended.trakt.selectedLists",
  "anime.showlistDefaultAnime",
]);
const sections = [...new Set(fields.map((field) => field.section))];
function baseline(spec: FieldSpec): unknown {
  if (spec.type === "boolean") return false;
  if (spec.type === "list") return ["original"];
  const first = choices[spec.path]?.[0]?.value ?? spec.options?.[0];
  if (spec.type === "integer" || spec.type === "number") return first ? Number(first) : 1;
  return first ?? "original";
}

it.each(sections)(
  "%s: every declared ordinary setting submits the correct nested API field and value type",
  async (section) => {
    const specs = fields.filter(
      (spec) => spec.section === section && !spec.readOnly && !bespoke.has(spec.path),
    );
    const data: ConfigObject = { untouchedSecret: "keep-this-secret" };
    specs.forEach((spec) => setPath(data, spec.path, baseline(spec)));
    const initialSnapshot = structuredClone(data);
    const expected: ConfigObject = {};
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    client.setQueryData(["configuration"], optionConfiguration);
    render(
      <QueryClientProvider client={client}>
        <ConfigurationForm specs={specs} data={data} />
      </QueryClientProvider>,
    );
    for (const spec of specs) {
      const input = document.getElementById(
        (spec.id ?? `setting-${spec.path.replaceAll(".", "__")}`).replace(/\s+/g, "-"),
      );
      expect(input, `Missing accessible control for ${spec.path}`).not.toBeNull();
      if (input instanceof HTMLInputElement && input.type === "checkbox") {
        fireEvent.click(input);
        setPath(expected, spec.path, true);
      } else if (input instanceof HTMLSelectElement) {
        const option = [...input.options].find(
          (option) => option.value !== input.value && option.value !== "",
        );
        expect(option, `${spec.path} needs an alternative selectable value`).toBeDefined();
        fireEvent.change(input, { target: { value: option!.value } });
        setPath(
          expected,
          spec.path,
          spec.type === "integer" || spec.type === "number" ? Number(option!.value) : option!.value,
        );
      } else {
        const limits = numericSettingLimits(spec, data);
        let numericValue = Math.min(
          limits.max ?? Infinity,
          Math.max(limits.min ?? -Infinity, spec.type === "integer" ? 2 : 2.5),
        );
        if (numericValue === getPath(data, spec.path))
          numericValue = limits.min ?? numericValue + 1;
        const value =
          spec.type === "list"
            ? "  first item  \nsecond item\n"
            : spec.type === "integer"
              ? String(numericValue)
              : spec.type === "number"
                ? String(numericValue)
                : "changed fixture";
        fireEvent.change(input!, { target: { value } });
        setPath(
          expected,
          spec.path,
          spec.type === "list"
            ? ["first item", "second item"]
            : spec.type === "integer"
              ? numericValue
              : spec.type === "number"
                ? numericValue
                : value,
        );
      }
    }
    fireEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
    await waitFor(() =>
      expect(
        vi.mocked(api).mock.calls.filter(([, options]) => options?.method === "PATCH"),
      ).toHaveLength(1),
    );
    const [path, options] = vi
      .mocked(api)
      .mock.calls.find(([, options]) => options?.method === "PATCH")!;
    expect(path).toBe("config/main");
    expect(options?.method).toBe("PATCH");
    expect(JSON.parse(String(options?.body))).toEqual(expected);
    expect(data).toEqual(initialSnapshot);
    expect(await screen.findByText("Settings saved.")).toBeInTheDocument();
  },
  // A section exercises every field in one mounted form; allow for coverage instrumentation.
  15_000,
);

it.each(fields.filter((spec) => !bespoke.has(spec.path)))(
  "$path: loading and saving unchanged data never resends or coerces it",
  (spec) => {
    const data: ConfigObject = {};
    setPath(data, spec.path, baseline(spec));
    const initial = initialValues([spec], data);
    expect(changedPatch([spec], initial, initial, data)).toEqual({});
    expect(getPath(data, spec.path)).toEqual(baseline(spec));
  },
);

it("keeps root directory defaults numeric and clears lists without empty entries", () => {
  const spec = fields.find((field) => field.path === "rootDirs")!;
  const data = { rootDirs: [0, "/tv/first", "/tv/second"] };
  const initial = initialValues([spec], data);
  expect(
    changedPatch([spec], { fields: { rootDirs: "1\n/tv/first\n/tv/second" } }, initial, data),
  ).toEqual({ rootDirs: [1, "/tv/first", "/tv/second"] });
  expect(changedPatch([spec], { fields: { rootDirs: "" } }, initial, data)).toEqual({
    rootDirs: [],
  });
});

it("preserves numeric lists when existing provider categories are numeric", () => {
  const spec: FieldSpec = {
    path: "catIds",
    section: "provider",
    type: "list",
    group: "Search",
    label: "Categories",
    hint: "",
  };
  const data = { catIds: [5030, 5040] };
  expect(
    changedPatch([spec], { fields: { catIds: "5030\n5070" } }, initialValues([spec], data), data),
  ).toEqual({ catIds: [5030, 5070] });
});
