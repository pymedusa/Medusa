import { useRouterState } from "@tanstack/react-router";
import type { SettingsTab } from "./settings-tabs";

export function useSettingsTab(tabs: SettingsTab[]) {
  const hash = useRouterState({ select: (state) => state.location.hash });
  let tabId = hash;
  try {
    tabId = decodeURIComponent(hash);
  } catch {
    /* Invalid fragments select the first tab. */
  }
  return tabs.find((tab) => tab.id === tabId)?.id ?? tabs[0]?.id ?? "";
}
