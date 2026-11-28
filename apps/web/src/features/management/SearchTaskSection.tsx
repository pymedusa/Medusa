import { text } from "../activity/data";
import type { Row } from "../activity/data";
type Props = {
  title: string;
  scheduler?: Row;
  disabled: boolean;
  onForce: () => void;
  onPause?: () => void;
  paused?: boolean;
};
export function SearchTaskSection({ title, scheduler, disabled, onForce, onPause, paused }: Props) {
  return (
    <section className="search-task-section">
      <h2>{title}:</h2>
      <div className="toolbar">
        <button
          type="button"
          className="button secondary"
          disabled={disabled || scheduler?.isEnabled === false}
          onClick={onForce}
        >
          Force
        </button>
        {onPause && (
          <button type="button" className="button secondary" disabled={disabled} onClick={onPause}>
            {paused ? "Unpause" : "Pause"}
          </button>
        )}
        <span>
          {scheduler?.isEnabled === false
            ? "Disabled"
            : paused
              ? "Paused"
              : scheduler?.isActive
                ? "Currently running"
                : "Not in progress"}
        </span>
        {scheduler?.nextRun !== undefined && (
          <span className="muted">
            Next run:{" "}
            {typeof scheduler.nextRun === "number"
              ? `${Math.ceil(scheduler.nextRun / 60000)} min`
              : text(scheduler.nextRun)}
          </span>
        )}
      </div>
    </section>
  );
}
