import { TanStackDevtools } from "@tanstack/react-devtools";
import { ReactQueryDevtoolsPanel } from "@tanstack/react-query-devtools";
import { TanStackRouterDevtoolsPanel } from "@tanstack/react-router-devtools";
import { formDevtoolsPlugin } from "@tanstack/react-form-devtools";
import { router } from "../router";
export function DevelopmentTools() {
  return (
    <div className="medusa-devtools">
      <TanStackDevtools
        eventBusConfig={{ connectToServerBus: false }}
        plugins={[
          { name: "TanStack Query", render: <ReactQueryDevtoolsPanel /> },
          { name: "TanStack Router", render: <TanStackRouterDevtoolsPanel router={router} /> },
          formDevtoolsPlugin(),
        ]}
      />
    </div>
  );
}
