export function LibraryColumns({
  columns,
  hidden,
  onToggle,
}: {
  columns: string[];
  hidden: string[];
  onToggle: (column: string) => void;
}) {
  return (
    <details className="library-column-chooser">
      <summary>Columns</summary>
      <div>
        {columns.map((column) => (
          <label key={column}>
            <input
              type="checkbox"
              checked={!hidden.includes(column)}
              onChange={() => onToggle(column)}
            />
            {column}
          </label>
        ))}
      </div>
    </details>
  );
}
