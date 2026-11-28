import { expect, it } from "vitest";
import {
  combineQualityProfile,
  qualityProfilePreset,
  splitQualityProfile,
} from "./quality-profile";

it("preserves the API's unsigned allowed/preferred quality bitmasks", () => {
  const profile = { allowed: [1, 2], preferred: [32768] };
  const encoded = combineQualityProfile(profile);
  expect(encoded).toBe(2147483651);
  expect(
    splitQualityProfile(encoded, [
      { value: 0, name: "N/A" },
      { value: 1, name: "SDTV" },
      { value: 2, name: "SD DVD" },
      { value: 4, name: "HDTV" },
      { value: 32768, name: "Unknown" },
    ]),
  ).toEqual(profile);
});
it("matches a preset only when both allowed and upgrade qualities match", () => {
  const sd = { value: 3, name: "SD", key: "sd" };
  expect(qualityProfilePreset({ allowed: [2, 1], preferred: [] }, [sd])).toEqual(sd);
  expect(qualityProfilePreset({ allowed: [1, 2], preferred: [4] }, [sd])).toBeUndefined();
});
