import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { errorText, json } from "./library-data";
import type { ShowQualityProfile } from "./quality-profile";
export function ShowQualityPrediction({
  slug,
  value,
}: {
  slug: string;
  value: ShowQualityProfile;
}) {
  const client = useQueryClient();
  const queryKey = [
    "show-quality-backlog",
    { slug, allowed: value.allowed, preferred: value.preferred },
  ];
  const prediction = useQuery({
    queryKey,
    queryFn: () =>
      api<{ existing: number; new: number }>(
        `series/${slug}/legacy/backlogged?${new URLSearchParams({ allowed: value.allowed.join(","), preferred: value.preferred.join(",") })}`,
      ),
    enabled: value.allowed.length + value.preferred.length > 0,
  });
  const archive = useMutation({
    mutationFn: () => api(`series/${slug}/operation`, json("POST", { type: "ARCHIVE_EPISODES" })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["show-quality-backlog", { slug }] }),
  });
  const current = prediction.data;
  return (
    <div className="show-quality-prediction">
      {prediction.error && (
        <p className="error">Failed to get backlog prediction: {errorText(prediction.error)}</p>
      )}
      {current && typeof current.existing === "number" && (
        <>
          <p>
            Current backlog: <strong>{current.existing}</strong> episodes
          </p>
          {current.new === current.existing ? (
            <p>This change won't affect your backlogged episodes</p>
          ) : (
            <p>
              {current.new > current.existing && <strong>WARNING: </strong>}New backlog:{" "}
              <strong>{current.new}</strong> episodes. Backlog will{" "}
              {current.new > current.existing ? "increase" : "decrease"} by{" "}
              {Math.abs(current.new - current.existing)} episodes.
            </p>
          )}
          {current.new > current.existing && (
            <>
              <p>
                <strong>Archive downloaded episodes that are not currently in backlog.</strong>
                <br />
                Avoids unnecessarily increasing your backlog.
              </p>
              <button
                type="button"
                disabled={archive.isPending || archive.isSuccess}
                onClick={() => archive.mutate()}
              >
                {archive.isPending
                  ? "Archiving..."
                  : archive.isSuccess
                    ? "Finished"
                    : "Archive episodes"}
              </button>
            </>
          )}
        </>
      )}
      {archive.error && <p role="alert">{errorText(archive.error)}</p>}
      {archive.isSuccess && <output>Successfully archived episodes.</output>}
    </div>
  );
}
