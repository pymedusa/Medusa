const explanations: Record<string, string> = {
  SHUTDOWN: "Medusa will stop. You will need to start it again on the server.",
  RESTART: "Active connections will close while Medusa restarts.",
  RESTOREFROMZIP: "The selected backup will replace application data after a restart.",
};
type Props = {
  label: string;
  action: string;
  disabled: boolean;
  onConfirm: () => void;
  onCancel: () => void;
};
export function SystemConfirmation({ label, action, disabled, onConfirm, onCancel }: Props) {
  return (
    <div className="panel">
      <h2>Confirm {label}</h2>
      <p>{explanations[action] ?? "Run this operation now?"}</p>
      <div className="toolbar">
        <button type="button" className="button" disabled={disabled} onClick={onConfirm}>
          Confirm
        </button>
        <button type="button" className="button secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
