import { ShowSelector } from "./ShowSelector";
import { useContext } from "react";
import { createPortal } from "react-dom";
import { PageSubmenuContext } from "../../components/page-submenu-context";
import { AppLink } from "../../components/AppLink";
import { showPath, type LibraryShow } from "./library-data";
import "./show-actions.css";

export function ShowActions({
  show,
  pending,
  onAction,
}: {
  show: LibraryShow;
  pending: boolean;
  onAction: (operation: "pause" | "remove" | "rescan" | "update") => void;
}) {
  const host = useContext(PageSubmenuContext);
  const slug = show.id.slug;
  const navigation = (
    <div className="show-actions-wrapper">
      <div className="show-actions-container">
        <nav className="show-actions" aria-label="Show actions">
          <ShowSelector slug={slug} />
          <AppLink href={showPath(slug, "editShow")} className="show-action-button">
            <span className="show-action-icon icon-pencil" aria-hidden="true" />
            Edit
          </AppLink>
          <button
            type="button"
            className="show-action-button"
            disabled={pending}
            onClick={() => onAction("pause")}
          >
            <span
              className={`show-action-icon ${show.config.paused ? "icon-play" : "icon-pause"}`}
              aria-hidden="true"
            />
            {show.config.paused ? "Resume" : "Pause"}
          </button>
          <button
            type="button"
            className="show-action-button"
            disabled={pending}
            onClick={() => {
              if (window.confirm(`Remove ${show.title} from Medusa? Files will stay on disk.`))
                onAction("remove");
            }}
          >
            <span className="show-action-icon icon-trash" aria-hidden="true" />
            Remove
          </button>
          <button
            type="button"
            className="show-action-button"
            disabled={pending}
            onClick={() => onAction("rescan")}
          >
            <span className="show-action-icon icon-refresh" aria-hidden="true" />
            Rescan files
          </button>
          <button
            type="button"
            className="show-action-button"
            disabled={pending}
            onClick={() => onAction("update")}
          >
            <span className="show-action-icon icon-transfer" aria-hidden="true" />
            Force Full Update
          </button>
          <AppLink href={showPath(slug, "testRename")} className="show-action-button">
            <span className="show-action-icon icon-tag" aria-hidden="true" />
            Preview Rename
          </AppLink>
        </nav>
      </div>
    </div>
  );
  return host ? createPortal(navigation, host) : navigation;
}
