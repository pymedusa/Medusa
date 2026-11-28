import { useEffect, useId, useRef } from "react";
import { webRoot } from "../lib/api";

export function HeaderActionDialog({
  action,
  onClose,
}: {
  action: "logout" | "checkUpdates";
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="header-action-dialog"
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id={id}>{action === "logout" ? "Logout" : "New version"}</h2>
      <p>
        {action === "logout"
          ? "Are you sure you want to logout from Medusa?"
          : "New version available, update now?"}
      </p>
      <div className="toolbar">
        <a
          className="button"
          href={`${webRoot}${action === "logout" ? "/logout" : "/home/update"}`}
        >
          Yes
        </a>
        <button type="button" className="button secondary" onClick={onClose}>
          Cancel
        </button>
      </div>
    </dialog>
  );
}
