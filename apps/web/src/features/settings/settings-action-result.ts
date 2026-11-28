import { object } from "./configuration";
export function settingsActionResult(value: unknown) {
  if (typeof value !== "string") return object(value);
  try {
    return object(JSON.parse(value));
  } catch {
    return { message: value };
  }
}
