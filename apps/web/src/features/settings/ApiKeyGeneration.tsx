import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, clearSession, webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";

export function ApiKeyGeneration() {
  const [confirm, setConfirm] = useState(false);
  const client = useQueryClient();
  const generate = useMutation({
    mutationFn: async () => {
      const key = await webRequest<string>("config/general/generate_api_key");
      if (typeof key !== "string" || !/^[a-f0-9]{32}$/i.test(key))
        throw new Error("The server did not return a valid API key.");
      await api("config/main", {
        method: "PATCH",
        body: JSON.stringify({ webInterface: { apiKey: key } }),
      });
      clearSession();
    },
    onSuccess: async () => {
      setConfirm(false);
      await refreshConfiguration(client);
    },
  });
  return (
    <section className="panel">
      <h2>API key</h2>
      <button
        type="button"
        className="button secondary"
        onClick={() => setConfirm(true)}
        disabled={generate.isPending}
      >
        Generate new API key
      </button>
      {confirm && (
        <div>
          <p>Replace the current API key? Applications using it will need the new key.</p>
          <button
            type="button"
            className="button"
            disabled={generate.isPending}
            onClick={() => generate.mutate()}
          >
            Replace API key
          </button>
          <button
            type="button"
            className="button secondary"
            disabled={generate.isPending}
            onClick={() => setConfirm(false)}
          >
            Cancel
          </button>
        </div>
      )}
      {generate.isError && (
        <p role="alert" className="error">
          {generate.error.message}
        </p>
      )}
      {generate.isSuccess && <output>A new API key has been saved.</output>}
    </section>
  );
}
