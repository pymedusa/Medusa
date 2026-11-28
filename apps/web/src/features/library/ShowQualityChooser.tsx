import { ShowQualityPrediction } from "./ShowQualityPrediction";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import {
  qualityProfilePreset,
  splitQualityProfile,
  type QualityDefinition,
  type ShowQualityProfile,
} from "./quality-profile";
export function ShowQualityChooser({
  value,
  onChange,
  slug,
}: {
  value: ShowQualityProfile;
  slug?: string;
  onChange: (profile: ShowQualityProfile) => void;
}) {
  const [custom, setCustom] = useState(false);
  const constants = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities?: { values?: QualityDefinition[]; presets?: QualityDefinition[] } }>(
        "config/consts",
      ),
  });
  const qualities = constants.data?.qualities?.values?.filter((quality) => quality.value > 0) ?? [];
  const presets = constants.data?.qualities?.presets ?? [];
  const preset = qualityProfilePreset(value, presets);
  const selected = custom ? "custom" : preset ? String(preset.value) : "custom";
  const names = (values: number[]) =>
    values
      .map((value) => qualities.find((quality) => quality.value === value)?.name ?? value)
      .join(", ");
  return (
    <div className="show-quality-chooser">
      <select
        id="show-quality-preset"
        aria-label="Quality preset"
        value={selected}
        onChange={(event) => {
          setCustom(event.target.value === "custom");
          if (event.target.value !== "custom")
            onChange(splitQualityProfile(Number(event.target.value), qualities));
        }}
      >
        <option value="custom">Custom</option>
        {presets.map((option) => (
          <option key={option.value} value={option.value}>
            {option.name}
          </option>
        ))}
      </select>
      {selected === "custom" && (
        <div className="show-custom-quality">
          <p>
            <strong>Preferred</strong> qualities will replace those in <strong>allowed</strong>,
            even if they are lower.
          </p>
          <div className="show-quality-lists">
            {(["allowed", "preferred"] as const).map((key) => (
              <label key={key}>
                {key === "allowed" ? "Allowed" : "Preferred"}
                <select
                  multiple
                  size={Math.max(2, qualities.length)}
                  aria-label={key === "allowed" ? "Allowed qualities" : "Preferred qualities"}
                  disabled={key === "preferred" && !value.allowed.length}
                  value={value[key].map(String)}
                  onChange={(event) =>
                    onChange({
                      ...value,
                      [key]: Array.from(event.target.selectedOptions, (option) =>
                        Number(option.value),
                      ),
                    })
                  }
                >
                  {qualities.map((quality) => (
                    <option key={quality.value} value={quality.value}>
                      {quality.name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
        </div>
      )}
      <div className="show-quality-explanation">
        <strong>Quality setting explanation:</strong>
        {value.allowed.length ? (
          <>
            <p>
              This will download <strong>any</strong> of these qualities
              {value.preferred.length ? ":" : " and then stops searching:"}{" "}
              <strong>{names(value.allowed)}</strong>
            </p>
            {value.preferred.length > 0 && (
              <p>
                But it will stop searching when one of these is downloaded:{" "}
                <strong>{names(value.preferred)}</strong>
              </p>
            )}
          </>
        ) : (
          <p>Please select at least one allowed quality.</p>
        )}
      </div>
      {slug && <ShowQualityPrediction slug={slug} value={value} />}
      {constants.error && (
        <p role="alert">Unable to load qualities. Refresh this page to try again.</p>
      )}
    </div>
  );
}
