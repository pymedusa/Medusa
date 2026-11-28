export function readSearchPreference<T>(key: string, fallback: T): T {
  const prefix = `showResults-${key}=`;
  const encoded = document.cookie
    .split("; ")
    .find((value) => value.startsWith(prefix))
    ?.slice(prefix.length);
  if (!encoded) return fallback;
  try {
    return JSON.parse(decodeURIComponent(encoded)) as T;
  } catch {
    return fallback;
  }
}
export function writeSearchPreference(key: string, value: unknown) {
  document.cookie = `showResults-${key}=${encodeURIComponent(JSON.stringify(value))}; path=/; max-age=31536000; SameSite=Lax`;
}
