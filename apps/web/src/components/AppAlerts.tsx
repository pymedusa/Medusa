import { useSystemInfo } from "../lib/use-system-info";
export function AppAlerts() {
  const { data } = useSystemInfo();
  if (!data || data.branch === null || data.branch === "master") return null;
  return (
    <div className="app-alerts">
      <div className="branch-warning" role="alert">
        You're using the {data.branch} branch. Please use 'master' unless specifically asked
      </div>
    </div>
  );
}
