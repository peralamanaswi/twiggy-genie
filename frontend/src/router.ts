import { useCallback, useEffect, useState } from "react";

export type AppRoute = "/" | "/login" | "/signup" | "/app";

function normalizeRoute(raw: string): AppRoute {
  const path = raw.replace(/\/+$/, "") || "/";
  if (path === "/login" || path === "/signup" || path === "/app") return path;
  return "/";
}

export function navigate(to: AppRoute, { replace = false }: { replace?: boolean } = {}): void {
  if (window.location.pathname === to) return;
  if (replace) window.history.replaceState({}, "", to);
  else window.history.pushState({}, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo({ top: 0, behavior: "auto" });
}

export function useAppRoute(): [AppRoute, (to: AppRoute, opts?: { replace?: boolean }) => void] {
  const [route, setRoute] = useState<AppRoute>(() => normalizeRoute(window.location.pathname));

  useEffect(() => {
    const onPop = () => setRoute(normalizeRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const go = useCallback((to: AppRoute, opts?: { replace?: boolean }) => {
    navigate(to, opts);
  }, []);

  return [route, go];
}
