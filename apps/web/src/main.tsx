import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { DbProvider } from "@tanstack/react-db";
import { RouterProvider } from "@tanstack/react-router";
import { queryClient } from "./lib/query-client";
import { dbClient } from "./lib/collections";
import { router } from "./router";
import "./styles.css";
const DevelopmentTools = import.meta.env.DEV
  ? lazy(() =>
      import("./components/DevelopmentTools").then((module) => ({
        default: module.DevelopmentTools,
      })),
    )
  : null;
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <DbProvider client={dbClient}>
        <RouterProvider router={router} />
        {DevelopmentTools && (
          <Suspense fallback={null}>
            <DevelopmentTools />
          </Suspense>
        )}
      </DbProvider>
    </QueryClientProvider>
  </StrictMode>,
);
