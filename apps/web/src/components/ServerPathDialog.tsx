import { queryKeys } from "../lib/query-keys";
import { useEffect, useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Folder, File } from "lucide-react";
import { webRequest } from "../lib/api";

type BrowserEntry = { name: string; path: string; isFile?: boolean };
type BrowserResponse = [{ currentPath: string }, ...BrowserEntry[]];

export function ServerPathDialog({
  initialPath,
  includeFiles,
  title,
  onSelect,
  onClose,
}: {
  initialPath: string;
  includeFiles: boolean;
  title: string;
  onSelect: (path: string) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [path, setPath] = useState(initialPath);
  const [address, setAddress] = useState(initialPath);
  const listing = useQuery({
    queryKey: queryKeys.serverPaths({ path, includeFiles }),
    queryFn: async () => {
      const parameters = new URLSearchParams({ path, includeFiles: String(Number(includeFiles)) });
      const result = await webRequest<BrowserResponse | string>(`/browser/?${parameters}`);
      return typeof result === "string" ? (JSON.parse(result) as BrowserResponse) : result;
    },
    staleTime: 0,
  });
  const currentPath = listing.data?.[0].currentPath ?? path;
  const entries = listing.data?.slice(1) as BrowserEntry[] | undefined;
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="server-path-dialog"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id={titleId}>{title}</h2>
      <label className="field" htmlFor={`${titleId}-path`}>
        Path
      </label>
      <div className="file-browser-input">
        <input
          id={`${titleId}-path`}
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Enter") {
              event.preventDefault();
              setPath(address);
            }
          }}
        />
        <button
          type="button"
          className="button secondary"
          onClick={() => {
            if (address === path) void listing.refetch();
            else setPath(address);
          }}
        >
          Go
        </button>
      </div>
      <p className="browser-current-path">{currentPath || "/"}</p>
      {listing.isPending && <output>Loading folders…</output>}
      {listing.isError && (
        <p className="error" role="alert">
          {listing.error.message}
        </p>
      )}
      <ul className="browser-file-list">
        {entries?.map((entry) => (
          <li key={entry.path}>
            <button
              type="button"
              onClick={() => {
                if (entry.isFile) onSelect(entry.path);
                else {
                  setPath(entry.path);
                  setAddress(entry.path);
                }
              }}
            >
              {entry.isFile ? (
                <File size={16} aria-hidden="true" />
              ) : (
                <Folder size={16} aria-hidden="true" />
              )}
              {entry.name}
            </button>
          </li>
        ))}
      </ul>
      <div className="toolbar">
        <button
          className="button"
          type="button"
          disabled={!listing.data || listing.isFetching || includeFiles}
          onClick={() => onSelect(currentPath)}
        >
          Ok
        </button>
        <button className="button secondary" type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </dialog>
  );
}
