import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { refreshConfiguration } from "../../lib/refresh-configuration";

export function ThemeSelect({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const client = useQueryClient();
  const theme = useMutation({
    mutationFn: (themeName: string) =>
      api("config/main", { method: "PATCH", body: JSON.stringify({ layout: { themeName } }) }),
    onSuccess: async (_result, themeName) => {
      document.documentElement.dataset.theme = themeName;
      onChange(themeName);
      await refreshConfiguration(client, { layout: { themeName } });
    },
  });
  return (
    <div>
      <select
        id={id}
        aria-label="Theme"
        value={value}
        disabled={theme.isPending}
        onChange={(event) => theme.mutate(event.target.value)}
      >
        <option value="dark">Dark</option>
        <option value="light">Light</option>
      </select>
      {theme.isPending && <output>Saving theme…</output>}
      {theme.isError && (
        <p role="alert" className="error">
          {theme.error.message}
        </p>
      )}
    </div>
  );
}
