import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import type { ConfigObject } from "./configuration";
import { namingPreviewParameters } from "./naming-preview";

export function NamingPreview({ config }: { config: ConfigObject }) {
  const [style, setStyle] = useState("standard");
  const params = namingPreviewParameters(config, style);
  const signature = params.toString();
  const preview = useMutation({
    mutationFn: async (parameters: string) => {
      const [sample, valid] = await Promise.all([
        webRequest<string>(`config/postProcessing/testNaming?${parameters}`),
        webRequest<string>(`config/postProcessing/isNamingValid?${parameters}`),
      ]);
      return { sample, valid, parameters };
    },
  });
  return (
    <section className="panel">
      <h2>Preview episode naming</h2>
      <label className="field">
        Show type
        <select value={style} onChange={(event) => setStyle(event.target.value)}>
          <option value="standard">Standard</option>
          <option value="anime">Anime</option>
          <option value="date">Air by date</option>
          <option value="sports">Sports</option>
        </select>
      </label>
      <p>
        Pattern to preview: <code>{params.get("pattern") || "No pattern configured"}</code>
      </p>
      <button
        className="button secondary"
        type="button"
        disabled={preview.isPending || !params.get("pattern")}
        onClick={() => preview.mutate(signature)}
      >
        Preview naming
      </button>
      {preview.isError && (
        <p className="error" role="alert">
          {preview.error.message}
        </p>
      )}
      {preview.data?.parameters === signature && (
        <output>
          <strong>
            {preview.data.valid === "valid"
              ? "Valid pattern"
              : preview.data.valid === "seasonfolders"
                ? "Valid; season folders required"
                : "Invalid pattern"}
          </strong>
          <br />
          {preview.data.sample}
        </output>
      )}
    </section>
  );
}
