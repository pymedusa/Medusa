import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, webRequest } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { getPath, type ConfigObject } from "./configuration";
import { settingsActionResult } from "./settings-action-result";

export function useNmjDiscovery(version: 1 | 2, config: ConfigObject) {
  const [instance, setInstance] = useState("0");
  const client = useQueryClient();
  const name = version === 1 ? "NMJ" : "NMJv2";
  const key = version === 1 ? "nmj" : "nmjv2";
  const host = String(getPath(config, `notifiers.${key}.host`) ?? "");
  const discover = useMutation({
    mutationFn: async () => {
      const params = new URLSearchParams({ host });
      if (version === 2) {
        params.set("dbloc", String(getPath(config, "notifiers.nmjv2.dbloc") ?? "local"));
        params.set("instance", instance);
      }
      return settingsActionResult(await webRequest(`home/settings${name}?${params}`));
    },
    // Discovery updates the runtime notifier settings on the server.
    onSuccess: () => refreshConfiguration(client),
  });
  const save = useMutation({
    mutationFn: () =>
      api("config/main", {
        method: "PATCH",
        body: JSON.stringify({
          notifiers: {
            [key]: {
              database: String(discover.data?.database ?? ""),
              ...(version === 1 ? { mount: String(discover.data?.mount ?? "") } : {}),
            },
          },
        }),
      }),
    onSuccess: () => refreshConfiguration(client),
  });
  return { instance, setInstance, name, host, discover, save };
}
