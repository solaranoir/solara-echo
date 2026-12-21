import { useSyncExternalStore } from "react";

export type AppView = "solaraecho";

export const VIEW_HASH: Record<AppView, string> = {
  solaraecho: "#/solaraecho",
};

export function viewForHash(hash: string): AppView {
  const view = hash.replace(/^#\/?/, "").split(/[/?]/)[0];
  return view === "solaraecho" ? "solaraecho" : "solaraecho";
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

/** Hash-based view routing matching Radio Atlas's frontend/src/appView.ts convention (ADR-001). */
export function useAppView(): AppView {
  return useSyncExternalStore(
    subscribe,
    () => viewForHash(window.location.hash),
    () => "solaraecho",
  );
}
