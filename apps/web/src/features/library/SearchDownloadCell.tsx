import type { SearchResult } from "./search-data";

export function SearchDownloadCell({
  result,
  pending,
  sent,
  onDownload,
}: {
  result: SearchResult;
  pending: boolean;
  sent: boolean;
  onDownload: (result: SearchResult) => void;
}) {
  return (
    <button
      type="button"
      className="button secondary"
      disabled={pending || sent}
      onClick={() => onDownload(result)}
    >
      {sent ? "Sent" : "Download"}
    </button>
  );
}
