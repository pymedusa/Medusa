import { describe, expect, it } from "vitest";
import { settingOptions, staticSettingOptions } from "./setting-options";
import type { FieldSpec } from "./configuration";

const field = (path: string): FieldSpec => ({
  path,
  type: "string",
  section: "general",
  label: path,
  hint: "",
  group: "Options",
});
const configuration = {
  indexers: {
    indexers: {
      tvdb: { id: 1, name: "TVDBv2" },
      tvmaze: { id: 3, name: "TVmaze" },
      tmdb: { id: 4, name: "TMDB" },
      imdb: { id: 10, name: "IMDb" },
    },
    main: {
      validLanguages: ["en", "de"],
      traktIndexers: { tvdb: 1, tmdb: 4, imdb: 10, trakt: 12 },
    },
  },
  main: {
    datePresets: ["%Y-%m-%d", "%d/%m/%Y"],
    timePresets: ["%I:%M:%S %p", "%H:%M:%S"],
    skipRemovedFiles: false,
  },
  consts: {
    statuses: [
      { key: "skipped", value: 5, name: "Skipped" },
      { key: "ignored", value: 7, name: "Ignored" },
      { key: "archived", value: 6, name: "Archived" },
      { key: "wanted", value: 3, name: "Wanted" },
    ],
  },
  clients: { torrents: { method: "transmission" } },
  postprocessing: { multiEpStrings: { 1: "Repeat", 4: "Duplicate", 2: "Extend" } },
};
const values = (path: string) => staticSettingOptions(field(path))?.map((option) => option.value);

describe("original settings choice contracts", () => {
  it("restores exact numeric/string API values rather than free-form alternatives", () => {
    expect(values("clients.nzb.nzbget.priority")).toEqual(["-100", "-50", "0", "50", "100", "900"]);
    expect(values("notifiers.prowl.priority")).toEqual(["-2", "-1", "0", "1", "2"]);
    expect(values("notifiers.pushover.priority")).toEqual(["-2", "-1", "0", "1", "2"]);
    expect(values("search.general.checkPropersInterval")).toEqual([
      "daily",
      "4h",
      "90m",
      "45m",
      "30m",
      "15m",
    ]);
    expect(values("clients.torrents.authType")).toEqual(["none", "basic", "digest"]);
    expect(values("logs.privacyLevel")).toEqual(["high", "normal", "low"]);
    expect(values("notifiers.trakt.methodAdd")).toEqual(["0", "1", "2"]);
    expect(values("notifiers.pushover.sound")).toContain("persistant");
    expect(values("postProcessing.processMethod")).toContain("keeplink");
    expect(values("layout.home")).toEqual(["poster", "small", "banner", "simple"]);
    expect(values("defaultPage")).toEqual(["home", "schedule", "history", "news", "IRC"]);
  });
  it("gets indexer identities and supported languages from the configuration API", () => {
    expect(settingOptions(field("indexerDefault"), configuration)).toEqual([
      { value: "0", label: "All Indexers" },
      { value: "1", label: "TVDBv2" },
      { value: "3", label: "TVmaze" },
      { value: "4", label: "TMDB" },
      { value: "10", label: "IMDb" },
    ]);
    expect(
      settingOptions(field("notifiers.trakt.defaultIndexer"), configuration)?.map(
        (option) => option.value,
      ),
    ).toEqual(["1", "4", "10"]);
    expect(settingOptions(field("indexerDefaultLanguage"), configuration)).toEqual([
      { value: "en", label: "English" },
      { value: "de", label: "German" },
    ]);
  });
  it("labels API date/time presets with formatted examples and preserves the system-default token", () => {
    const sample = new Date(2026, 10, 28, 15, 4, 5);
    expect(settingOptions(field("layout.dateStyle"), configuration, {}, sample)).toEqual([
      { value: "%x", label: "Use System Default" },
      { value: "%Y-%m-%d", label: "2026-11-28" },
      { value: "%d/%m/%Y", label: "28/11/2026" },
    ]);
    expect(settingOptions(field("layout.timeStyle"), configuration, {}, sample)).toEqual([
      { value: "%x", label: "Use System Default" },
      { value: "%I:%M:%S %p", label: "03:04:05 PM" },
      { value: "%H:%M:%S", label: "15:04:05" },
    ]);
  });
  it("uses draft dependencies for archived statuses and torrent data-removal support", () => {
    expect(
      settingOptions(field("epDefaultDeletedStatus"), configuration)?.map((option) => option.value),
    ).toEqual(["5", "7", "6"]);
    expect(
      settingOptions(field("epDefaultDeletedStatus"), configuration, {
        skipRemovedFiles: true,
      })?.map((option) => option.value),
    ).toEqual(["5", "7"]);
    const seed = field("postProcessing.downloadHandler.torrentSeedAction");
    expect(settingOptions(seed, configuration)?.map((option) => option.value)).toContain(
      "remove_with_data",
    );
    expect(
      settingOptions(seed, configuration, { "clients.torrents.method": "rtorrent" })?.map(
        (option) => option.value,
      ),
    ).toEqual(["", "remove", "pause"]);
  });
  it("uses API names for multi-episode styles and original anime numbering values", () => {
    for (const path of ["postProcessing.naming.multiEp", "postProcessing.naming.animeMultiEp"])
      expect(settingOptions(field(path), configuration)).toEqual([
        { value: "1", label: "Repeat" },
        { value: "2", label: "Extend" },
        { value: "4", label: "Duplicate" },
      ]);
    expect(values("postProcessing.naming.animeNamingType")).toEqual(["1", "2", "3"]);
  });
  it("honors catalog options for fields without a special contract", () => {
    expect(
      staticSettingOptions({ ...field("example"), options: ["firstChoice", "second"] }),
    ).toEqual([
      { value: "firstChoice", label: "first Choice" },
      { value: "second", label: "second" },
    ]);
  });
});
