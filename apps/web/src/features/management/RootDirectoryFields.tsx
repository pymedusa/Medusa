type Props = {
  roots: string[];
  overrides: Record<string, string>;
  onChange: (root: string, value: string) => void;
};
export function RootDirectoryFields({ roots, overrides, onChange }: Props) {
  return (
    <fieldset className="space-y-3">
      <legend>Library folders</legend>
      <p className="muted">
        Change a root folder to update selected show locations. Medusa will rescan the new location.
      </p>
      {roots.map((root) => (
        <label className="field" key={root}>
          New location for {root}
          <input
            required
            value={overrides[root] ?? root}
            onChange={(event) => onChange(root, event.target.value)}
          />
        </label>
      ))}
    </fieldset>
  );
}
