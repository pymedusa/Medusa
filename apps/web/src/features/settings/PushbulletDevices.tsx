import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { getPath, object, type ConfigObject } from "./configuration";
import { settingsActionResult } from "./settings-action-result";

export function PushbulletDevices({ config }: { config: ConfigObject }) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const key = String(getPath(config, "notifiers.pushbullet.api") ?? "");
  const value = selected ?? String(getPath(config, "notifiers.pushbullet.device") ?? "");
  // Device discovery is explicit and its result is local to this chooser.
  // oxlint-disable-next-line react-doctor/query-mutation-missing-invalidation
  const discover = useMutation({
    mutationFn: async () => {
      const response = settingsActionResult(
        await webRequest(`home/getPushbulletDevices?${new URLSearchParams({ api: key })}`),
      );
      if (!Array.isArray(response.devices))
        throw new Error(String(response.message ?? "Unable to load Pushbullet devices."));
      return response.devices
        .map(object)
        .filter((device) => device.active === true && typeof device.iden === "string");
    },
  });
  const save = useMutation({
    mutationFn: () =>
      api("config/main", {
        method: "PATCH",
        body: JSON.stringify({ notifiers: { pushbullet: { device: value } } }),
      }),
    onSuccess: () => refreshConfiguration(client),
  });
  return (
    <section className="panel">
      <h2>Pushbullet devices</h2>
      <p>Save your Pushbullet API key before refreshing devices.</p>
      <button
        type="button"
        className="button secondary"
        disabled={!key || discover.isPending}
        onClick={() => discover.mutate()}
      >
        Refresh Pushbullet devices
      </button>
      <label className="field">
        Pushbullet device
        <select value={value} onChange={(event) => setSelected(event.target.value)}>
          <option value="">All devices</option>
          {value && !discover.data?.some((device) => device.iden === value) && (
            <option value={value}>{value}</option>
          )}
          {discover.data?.map((device) => (
            <option key={String(device.iden)} value={String(device.iden)}>
              {String(device.nickname ?? device.iden)}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="button"
        disabled={save.isPending}
        onClick={() => save.mutate()}
      >
        Save Pushbullet device
      </button>
      {(discover.error || save.error) && (
        <p role="alert" className="error">
          {(discover.error || save.error)?.message}
        </p>
      )}
      {save.isSuccess && <output>Pushbullet device saved.</output>}
    </section>
  );
}
