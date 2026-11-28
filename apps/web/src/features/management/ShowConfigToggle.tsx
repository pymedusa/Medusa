import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { field, jsonBody, message, slug, text } from "../activity/data";
import type { Row } from "../activity/data";
export function ShowConfigToggle({
  show,
  option,
  label,
}: {
  show: Row;
  option: string;
  label: string;
}) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (value: boolean) =>
      api(`series/${slug(show)}`, {
        ...jsonBody({ config: { [option]: value } }),
        method: "PATCH",
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["manage-shows"] });
      void client.invalidateQueries({ queryKey: ["shows"] });
    },
  });
  return (
    <>
      <input
        type="checkbox"
        aria-label={`${label} ${text(show.title)}`}
        checked={Boolean(field(show, `config.${option}`))}
        disabled={mutation.isPending}
        onChange={(event) => mutation.mutate(event.target.checked)}
      />
      {mutation.error && (
        <span role="alert" className="error">
          {message(mutation.error)}
        </span>
      )}
    </>
  );
}
