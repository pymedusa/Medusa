import { AppLink } from "../../components/AppLink";
import type { Show } from "../../lib/types";
import { showPath } from "./library-data";

export function LibraryTable({ shows }: { shows: Show[] }) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Show Name</th>
            <th>Network</th>
            <th>Status</th>
            <th>Next Episode</th>
          </tr>
        </thead>
        <tbody>
          {shows.map((show) => (
            <tr key={show.id.slug}>
              <td>
                <AppLink href={showPath(show.id.slug)}>{show.title}</AppLink>
              </td>
              <td>{show.network}</td>
              <td>{show.config?.paused ? "Paused" : show.status}</td>
              <td>{String(show.nextAirDate ?? "")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
