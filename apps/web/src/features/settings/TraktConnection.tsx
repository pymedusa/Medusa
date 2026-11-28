import { useMutation, useQueryClient } from "@tanstack/react-query";
import { webRequest } from "../../lib/api";
import { object } from "./configuration";

function resultObject(value: unknown) {
  if (typeof value === "string") {
    try {
      return object(JSON.parse(value));
    } catch {
      return { result: value };
    }
  }
  return object(value);
}
export function TraktConnection() {
  const queryClient = useQueryClient();
  // Device-code acquisition returns ephemeral authorization data; there is no cached query to update.
  // oxlint-disable-next-line react-doctor/query-mutation-missing-invalidation
  const request = useMutation({
    mutationFn: async () => resultObject(await webRequest("home/requestTraktDeviceCodeOauth")),
  });
  const check = useMutation({
    mutationFn: async () => resultObject(await webRequest("home/checkTrakTokenOauth")),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["configuration"] }),
  });
  const sync = useMutation({
    onSuccess: () => queryClient.invalidateQueries(),
    mutationFn: async () => resultObject(await webRequest("home/forceTraktSync")),
  });
  const url = String(request.data?.verification_url ?? "");
  return (
    <section className="panel">
      <h2>Connect Trakt</h2>
      <p>
        Authorize Medusa to access your Trakt account. Save your Trakt application settings first.
      </p>
      <div className="toolbar">
        <button
          className="button"
          type="button"
          disabled={request.isPending}
          onClick={() => request.mutate()}
        >
          Request authorization code
        </button>
        <button
          className="button secondary"
          type="button"
          disabled={check.isPending || !request.data?.user_code}
          onClick={() => check.mutate()}
        >
          Check authorization
        </button>
        <button
          className="button secondary"
          type="button"
          disabled={sync.isPending}
          onClick={() => sync.mutate()}
        >
          Synchronize Trakt now
        </button>
      </div>
      {request.data?.user_code ? (
        <p>
          Enter <strong>{String(request.data.user_code)}</strong> at{" "}
          {url.startsWith("https://") ? (
            <a href={url} target="_blank" rel="noreferrer">
              Trakt authorization
            </a>
          ) : (
            "the Trakt authorization page"
          )}
          , then check authorization.
        </p>
      ) : null}
      {request.isError && (
        <p role="alert" className="error">
          {request.error.message}
        </p>
      )}
      {check.isError && (
        <p role="alert" className="error">
          {check.error.message}
        </p>
      )}
      {sync.isError && (
        <p role="alert" className="error">
          {sync.error.message}
        </p>
      )}
      {check.data && <output>{String(check.data.result)}</output>}
      {sync.data && <output>{String(sync.data.result)}</output>}
    </section>
  );
}
