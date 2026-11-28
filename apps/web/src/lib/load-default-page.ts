import { redirect } from "@tanstack/react-router";
import type { QueryClient } from "@tanstack/react-query";
import { api, webRoot } from "./api";

/** Only the entry URL follows the preference; explicitly visiting /home stays the library. */
export async function loadDefaultPage(pathname: string, client: QueryClient) {
  if (pathname !== "/" && pathname !== webRoot && pathname !== `${webRoot}/`) return;
  const settings = await client.fetchQuery({
    queryKey: ["root-dirs"],
    queryFn: () => api<{ defaultPage?: string }>("config/main"),
    staleTime: 30_000,
  });
  const page = settings.defaultPage ?? "home";
  if (!["home", "schedule", "history", "news", "IRC"].includes(page))
    throw new Error("The configured default page is invalid.");
  throw redirect({ to: `/${page}`, replace: true });
}
