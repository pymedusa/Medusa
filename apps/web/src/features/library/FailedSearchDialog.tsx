import { useEffect, useId, useRef } from "react";

export function FailedSearchDialog({
  episode,
  onSearch,
  onClose,
}: {
  episode: string;
  onSearch: (failed: boolean) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="header-action-dialog"
      aria-labelledby={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id={title}>Mark episode as failed and search?</h2>
      <p>
        Would you also like to mark episode {episode} as failed? This prevents the same release from
        being downloaded again.
      </p>
      <div className="toolbar">
        <button type="button" onClick={() => onSearch(false)}>
          No, search again
        </button>
        <button type="button" onClick={() => onSearch(true)}>
          Yes, mark failed and search
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </dialog>
  );
}
