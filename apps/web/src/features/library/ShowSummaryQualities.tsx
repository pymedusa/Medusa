import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { ShowQuality } from "./ShowQuality";
import type { LibraryShow } from "./library-data";
import { qualityProfilePreset, type QualityDefinition } from "./quality-profile";

export function ShowSummaryQualities({ show }: { show: LibraryShow }) {
  const constants = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () => api<{ qualities: { presets?: QualityDefinition[] } }>("config/consts"),
  });
  const profile = show.config.qualities ?? { allowed: [], preferred: [] };
  const preset = qualityProfilePreset(profile, constants.data?.qualities?.presets ?? []);
  return (
    <>
      {preset ? (
        <tr>
          <th scope="row">Quality:</th>
          <td>
            <span className={`summary-quality ${preset.key ?? "custom"}`}>{preset.name}</span>
          </td>
        </tr>
      ) : (
        <>
          {profile.allowed.length > 0 && (
            <tr>
              <th scope="row">Allowed Qualities:</th>
              <td>
                {profile.allowed.map((value, index) => (
                  <span key={value}>
                    {index > 0 && ", "}
                    <ShowQuality values={[value]} />
                  </span>
                ))}
              </td>
            </tr>
          )}
          {!!profile.preferred.length && (
            <tr>
              <th scope="row">Preferred Qualities:</th>
              <td>
                {profile.preferred.map((value, index) => (
                  <span key={value}>
                    {index > 0 && ", "}
                    <ShowQuality values={[value]} />
                  </span>
                ))}
              </td>
            </tr>
          )}
        </>
      )}
    </>
  );
}
