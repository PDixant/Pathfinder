/** Strict HTTP(S) destinations for opening stored or remote URLs. */

export function isWebUrl(value: unknown): value is string {
  if (typeof value !== "string" || !value) return false;
  if ([...value].some((c) => c.charCodeAt(0) < 32 || c === "\\" || /\s/.test(c))) return false;
  if (value.startsWith("//")) return false;
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
    if (!parsed.hostname || parsed.username || parsed.password) return false;
    if (parsed.port && Number(parsed.port) <= 0) return false;
    return true;
  } catch {
    return false;
  }
}

export function safeWebUrl(value: unknown): string | undefined {
  return isWebUrl(value) ? value : undefined;
}

export function openWebUrl(value: unknown): boolean {
  const url = safeWebUrl(value);
  if (!url) return false;
  window.open(url, "_blank", "noopener,noreferrer");
  return true;
}
