import type { ConfigObject } from "./configuration";
import { useNmjDiscovery } from "./useNmjDiscovery";

export function NmjDiscovery({ version, config }: { version: 1 | 2; config: ConfigObject }) {
  const { instance, setInstance, name, host, discover, save } = useNmjDiscovery(version, config);
  return (
    <section className="panel">
      <h2>{name} settings discovery</h2>
      <p>Save the Popcorn IP address first. The device must be powered on.</p>
      {version === 2 && (
        <label className="field">
          Database instance
          <select value={instance} onChange={(event) => setInstance(event.target.value)}>
            {Array.from({ length: 7 }, (_, index) => (
              <option key={index} value={index}>
                #{index + 1}
              </option>
            ))}
          </select>
        </label>
      )}
      <button
        type="button"
        className="button secondary"
        disabled={!host || discover.isPending}
        onClick={() => discover.mutate()}
      >
        {version === 1 ? "Get NMJ Settings" : "Find NMJv2 Database"}
      </button>
      {discover.isSuccess && <output>{String(discover.data.message ?? "")}</output>}
      {discover.data?.database ? (
        <div>
          <p>Database: {String(discover.data.database)}</p>
          {version === 1 && <p>Mount: {String(discover.data.mount ?? "")}</p>}
          <button
            type="button"
            className="button"
            disabled={save.isPending}
            onClick={() => save.mutate()}
          >
            Save discovered {name} settings
          </button>
        </div>
      ) : null}
      {(discover.error || save.error) && (
        <p role="alert" className="error">
          {(discover.error || save.error)?.message}
        </p>
      )}
      {save.isSuccess && <output>{name} settings saved.</output>}
    </section>
  );
}
