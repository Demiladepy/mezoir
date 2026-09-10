/** Client-side navigation for the Vite SPA. */

export function navigate(path: string) {
  if (/^https?:\/\//i.test(path)) {
    window.location.href = path;
    return;
  }
  if (path === window.location.pathname + window.location.hash) return;
  window.history.pushState({}, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function isInternalPath(href: string): boolean {
  return href.startsWith("/") && !href.startsWith("//");
}
