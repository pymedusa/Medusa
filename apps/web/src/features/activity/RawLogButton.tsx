import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { message } from "./data";
export function RawLogButton({ query }: { query: string }) {
  const [popupError, setPopupError] = useState("");
  const raw = useQuery({
    queryKey: ["raw-logs", { filters: Object.fromEntries(new URLSearchParams(query)) }],
    queryFn: () => api<string>(`log?${query}&raw=true`),
    enabled: false,
  });
  async function openRawLog() {
    const popup = window.open("", "_blank");
    if (!popup) {
      setPopupError("Allow popups to open the raw log in a new tab.");
      return;
    }
    setPopupError("");
    popup.opener = null;
    popup.document.title = "Medusa raw log";
    popup.document.body.textContent = "Loading logs…";
    const result = await raw.refetch();
    if (result.error) {
      popup.close();
      return;
    }
    const pre = popup.document.createElement("pre");
    pre.textContent = result.data ?? "";
    popup.document.body.replaceChildren(pre);
  }
  return (
    <>
      <button
        className="button secondary"
        type="button"
        disabled={raw.isFetching}
        onClick={() => void openRawLog()}
      >
        View raw log
      </button>
      {(popupError || raw.error) && (
        <span role="alert" className="error">
          {popupError || message(raw.error)}
        </span>
      )}
    </>
  );
}
