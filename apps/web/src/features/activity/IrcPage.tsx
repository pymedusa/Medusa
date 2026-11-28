import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { message, record } from "./data";
import type { Row } from "./data";
import "./activity.css";
export function IrcPage() {
  const query = useQuery({
    queryKey: ["general-settings"],
    queryFn: () => api<Row>("config/general"),
  });
  const username = String(record(query.data?.git).username || "MedusaUI|?");
  return (
    <section>
      <h1>IRC</h1>
      {query.isPending && <output>Loading chat…</output>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.data && (
        <iframe
          sandbox="allow-scripts allow-forms allow-popups"
          title="Medusa IRC channel"
          className="irc-frame"
          src={`https://kiwiirc.com/client/irc.freenode.net/?nick=${encodeURIComponent(username)}&theme=basic#pymedusa`}
        />
      )}
    </section>
  );
}
