export function logQuery(key: string, fallback: string): string {
  return new URLSearchParams(window.location.search).get(key) ?? fallback;
}
export function updateLogQuery(key: string, value: string) {
  const url = new URL(window.location.href);
  if (value) url.searchParams.set(key, value);
  else url.searchParams.delete(key);
  window.history.replaceState(window.history.state, "", url);
}
