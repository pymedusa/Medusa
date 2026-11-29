/** Same-origin transport. Signed browser sessions bootstrap short-lived API tokens. */
export const webRoot =
  document
    .querySelector<HTMLMetaElement>('meta[name="medusa-web-root"]')
    ?.content.replace(/\/$/, "") ?? "";
let accessToken: string | null = null;
let pendingToken: Promise<string> | null = null;
export class ApiError extends Error {
  error?: string;
  detail?: unknown;
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export function clearSession() {
  accessToken = null;
  pendingToken = null;
}
export async function readResponse<T>(response: Response): Promise<T> {
  if (response.ok && (response.status === 204 || response.headers.get("content-length") === "0"))
    return undefined as T;
  const text = await response.text();
  let value: unknown = text;
  if (text) {
    try {
      value = JSON.parse(text);
    } catch {
      /* Legacy web actions may return plain text or HTML. */
    }
  }
  if (!response.ok) {
    const error = value as { error?: string; detail?: unknown };
    const failure = new ApiError(
      typeof error?.error === "string"
        ? error.error
        : typeof error?.detail === "string"
          ? error.detail
          : `Request failed (${response.status})`,
      response.status,
    );
    // Retain documented error bodies for generated consumers as well as the
    // message/status used by existing UI error handling and retry policies.
    if (typeof error?.error === "string") failure.error = error.error;
    if (error?.detail !== undefined) failure.detail = error.detail;
    throw failure;
  }
  return value as T;
}
export async function sessionToken(): Promise<string> {
  if (accessToken) return accessToken;
  pendingToken ??= fetch(`${webRoot}/token`, { credentials: "same-origin", redirect: "manual" })
    .then(async (response) => {
      if (
        response.type === "opaqueredirect" ||
        response.status === 302 ||
        response.status === 401 ||
        response.status === 403
      )
        throw new ApiError("Please sign in to continue.", 401);
      const value = await readResponse<string>(response);
      if (typeof value !== "string" || value.split(".").length !== 3)
        throw new ApiError("Please sign in to continue.", 401);
      accessToken = value;
      return value;
    })
    .finally(() => {
      pendingToken = null;
    });
  return pendingToken;
}
export async function webRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (typeof options.body === "string" && !headers.has("Content-Type"))
    headers.set("Content-Type", "application/json");
  return readResponse<T>(
    await fetch(`${webRoot}/${path.replace(/^\//, "")}`, {
      ...options,
      headers,
      credentials: "same-origin",
    }),
  );
}
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = await sessionToken();
  const headers = new Headers(options.headers);
  headers.set("Authorization", `Bearer ${token}`);
  headers.set("Accept", "application/json");
  try {
    return await webRequest<T>(`api/v2/${path.replace(/^\//, "")}`, { ...options, headers });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) clearSession();
    throw error;
  }
}
export async function fetchAll<T>(path: string): Promise<T[]> {
  const results: T[] = [];
  for (let page = 1; ; page++) {
    const rows = await api<T[]>(`${path}${path.includes("?") ? "&" : "?"}limit=1000&page=${page}`);
    results.push(...rows);
    if (rows.length < 1000) return results;
  }
}

/** Read a server-paginated collection without discarding its total count. */
export async function apiPage<T>(path: string): Promise<{ data: T[]; total: number }> {
  const token = await sessionToken();
  const response = await fetch(`${webRoot}/api/v2/${path.replace(/^\//, "")}`, {
    credentials: "same-origin",
    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
  });
  try {
    const data = await readResponse<T[]>(response);
    const count = Number(response.headers.get("X-Pagination-Count"));
    return {
      data,
      total:
        response.headers.has("X-Pagination-Count") && Number.isFinite(count) ? count : data.length,
    };
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) clearSession();
    throw error;
  }
}
