/**
 * Small guards for values that come from outside the app (URL parameters, Semantic Scholar, paper metadata).
 * React already escapes text; these cover the two places it can't help: where we navigate, and link targets.
 */

/** A same-site path to go to after sign-in, or the fallback. Rejects other sites, `//host`, `/\host` and schemes. */
export function safeNextPath(next: string | null | undefined, fallback = "/library"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return fallback;
  try {
    const base = "https://citense.invalid";
    const url = new URL(next, base);
    if (url.origin !== base) return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}

/** An outside link we are willing to render: http(s) only (never javascript:, data: or vbscript: URLs). */
export function safeExternalUrl(href: string | null | undefined): string | undefined {
  if (!href) return undefined;
  try {
    const url = new URL(href);
    return url.protocol === "https:" || url.protocol === "http:" ? url.toString() : undefined;
  } catch {
    return undefined;
  }
}
