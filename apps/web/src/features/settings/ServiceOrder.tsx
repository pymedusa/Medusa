import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";
import { object, type ConfigObject } from "./configuration";

export function ServiceOrder({ services }: { services: unknown }) {
  const [items, setItems] = useState<ConfigObject[]>(
    Array.isArray(services) ? services.map(object) : [],
  );
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      api("config/main", {
        method: "PATCH",
        body: JSON.stringify({ subtitles: { services: items } }),
      }),
    onSuccess: () => refreshConfiguration(queryClient, { subtitles: { services: items } }),
  });
  const move = (index: number, delta: number) => {
    const next = [...items];
    const item = next.splice(index, 1)[0];
    if (item) next.splice(index + delta, 0, item);
    setItems(next);
  };
  return (
    <section className="panel">
      <h2>Subtitle providers</h2>
      <p>Enable providers and put them in the order Medusa should search.</p>
      <ol>
        {items.map((service, index) => (
          <li className="toolbar" key={String(service.name)}>
            <label>
              <input
                type="checkbox"
                checked={Boolean(service.enabled)}
                onChange={(event) =>
                  setItems(
                    items.map((item, position) =>
                      position === index ? { ...item, enabled: event.target.checked } : item,
                    ),
                  )
                }
              />{" "}
              {String(service.name)}
            </label>
            <button
              className="button secondary"
              type="button"
              disabled={index === 0}
              aria-label={`Move ${String(service.name)} earlier`}
              onClick={() => move(index, -1)}
            >
              Move up
            </button>
            <button
              className="button secondary"
              type="button"
              disabled={index === items.length - 1}
              aria-label={`Move ${String(service.name)} later`}
              onClick={() => move(index, 1)}
            >
              Move down
            </button>
          </li>
        ))}
      </ol>
      <button
        className="button"
        type="button"
        disabled={save.isPending}
        onClick={() => save.mutate()}
      >
        Save provider order
      </button>
      {save.isError && (
        <p role="alert" className="error">
          {save.error.message}
        </p>
      )}
      {save.isSuccess && <output className="success">Provider order saved.</output>}
    </section>
  );
}
