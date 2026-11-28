import { useSyncExternalStore } from "react";
import type { SettingsTab } from "./settings-tabs";
function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  window.addEventListener("popstate", onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
    window.removeEventListener("popstate", onChange);
  };
}
function snapshot() {
  try {
    return decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return "";
  }
}
export function useSettingsTab(tabs: SettingsTab[]) {
  const hash = useSyncExternalStore(subscribe, snapshot, () => "");
  return tabs.find((tab) => tab.id === hash)?.id ?? tabs[0]?.id ?? "";
}
