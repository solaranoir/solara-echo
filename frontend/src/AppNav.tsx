import { VIEW_HASH, type AppView } from "./appView";

export interface AppNavProps {
  current: AppView;
}

/** Navigation bar matching Radio Atlas's frontend/src/AppNav.tsx convention (ADR-001). */
export function AppNav({ current }: AppNavProps) {
  return (
    <nav className="app-nav" aria-label="Views">
      <a
        className="app-nav__link"
        href={VIEW_HASH.solaraecho}
        aria-current={current === "solaraecho" ? "page" : undefined}
      >
        SolaraEcho
      </a>
    </nav>
  );
}
