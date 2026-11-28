import { useQuery } from "@tanstack/react-query";
import DOMPurify from "dompurify";
import { api } from "../../lib/api";
import { message } from "./data";
export function InfoPage({ section }: { section: string }) {
  const news = section === "news";
  const query = useQuery({
    queryKey: ["information", section],
    queryFn: () => api<string>(news ? "internal/getNews" : "internal/getChangelog"),
    staleTime: 300000,
  });
  return (
    <section>
      <div className="page-heading">
        <h1>{news ? "Medusa news" : "Changelog"}</h1>
        <button className="button secondary" type="button" onClick={() => void query.refetch()}>
          Refresh
        </button>
      </div>
      {query.isPending && <p role="status">Loading {news ? "news" : "changes"}…</p>}
      {query.error && (
        <p role="alert" className="error">
          {message(query.error)}
        </p>
      )}
      {query.data && (
        <article
          className="panel prose max-w-none"
          dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(query.data) }}
        />
      )}
    </section>
  );
}
